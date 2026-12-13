# Windows PowerShell 5.1 integration test. Use only on an idle desktop with Excel installed.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
if (Get-Process -Name EXCEL -ErrorAction SilentlyContinue) { throw 'Excel is already in use' }

function Call-Provider($arg, $tool='document_provider') {
    $script:seq++
    $msg = @{jsonrpc='2.0'; id=$script:seq; method='tools/call'; params=@{name=$tool; arguments=$arg}}
    if ($tool -ne 'document_provider') { $msg.params['_meta']=@{'ash/document'=$binding.id} }
    $bytes = [Text.Encoding]::UTF8.GetBytes((ConvertTo-Json -InputObject $msg -Depth 10 -Compress) + [char]10)
    $proc.StandardInput.BaseStream.Write($bytes,0,$bytes.Length)
    $proc.StandardInput.BaseStream.Flush()
    $line = $proc.StandardOutput.ReadLineAsync()
    if (!$line.Wait(22000)) { throw 'Provider timed out' }
    $reply = ConvertFrom-Json -InputObject $line.Result
    if ($reply.error) { throw $reply.error.message }
    $result = ConvertFrom-Json -InputObject $reply.result.content[0].text
    [Console]::WriteLine("$($arg.action) $($arg.name) => $($result.kind)")
    return $result
}
function Read-Workbook { Call-Provider @{} 'read_range' }
function Test-Change($name, $payload, $expected='applied', $before=(Read-Workbook)) {
    if ($before.kind -ne 'text') { throw "Failed to read before $name" }
    $result = Call-Provider (@{revision=$before.revision} + $payload) $name
    if ($result.kind -ne $expected -or $result.saved) { throw "Unexpected response for $name. Expected $expected." }
}

try {
    $excel = New-Object -ComObject Excel.Application
    if ($excel.Workbooks.Count) { throw 'Excel already has workbooks' }
    $excel.Visible = $false
    $book = $excel.Workbooks.Add()
    $sheet = $book.ActiveSheet
    $sheet.Name = '费用'
    $sheet.Range('A1').Value2 = '金额'
    $sheet.Range('A2').Value2 = [double]10
    $sheet.Range('A3').Value2 = [double]20
    for ($j=0; $j -lt 15; $j++) {
        try { $attached = [Runtime.InteropServices.Marshal]::GetActiveObject('Excel.Application') } catch {}
        if ($attached) { break }
        Start-Sleep -Milliseconds 300
    }
    if (!$attached -or ![object]::ReferenceEquals($attached.ActiveWorkbook,$book)) { throw 'Cannot confirm test workbook through COM' }
    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo.FileName = (Get-Command node.exe).Source
    $proc.StartInfo.WorkingDirectory = (Get-Location).Path
    $proc.StartInfo.Arguments = 'src/plugins/sheets/0.5.0/server/provider.cjs'
    $proc.StartInfo.RedirectStandardInput = $true
    $proc.StartInfo.RedirectStandardOutput = $true
    $proc.StartInfo.StandardOutputEncoding = [Text.UTF8Encoding]::new($false)
    $proc.StartInfo.UseShellExecute = $false
    $proc.StartInfo.CreateNoWindow = $true
    [void]$proc.Start()
    $info = Call-Provider @{action='describe'}
    $binding = Call-Provider @{action='connect'}
    if ((Call-Provider @{action='bind';id=$binding.id}).kind -ne 'bound') { throw 'Binding failed' }
    if ($info.name -ne 'Microsoft Excel' -or $binding.kind -ne 'document' -or $binding.name -ne $book.Name) { throw 'Wrong provider or document' }
    $initial = Read-Workbook
    $body = ConvertFrom-Json -InputObject $initial.content
    if ($body.sheet -cne '费用' -or $body.range -ne 'A1:P32' -or $body.cells[0].value -cne '金额') { throw 'Wrong initial values' }
    Start-Sleep -Milliseconds 2100
    if ((Read-Workbook).revision -cne $initial.revision) { throw 'Snapshot changed during idle time' }
    $formula = @{sheet='费用'; range='A4'; formula='=SUM(A2:A3)'}
    $other = $excel.Workbooks.Add()
    if ((Read-Workbook).content -cne $initial.content) { throw 'Workbook binding changed' }
    Test-Change set_formula $formula inactive
    $other.Close($false)
    $other = $null
    if (![object]::ReferenceEquals($excel.ActiveWorkbook,$book)) { throw 'Cannot reactivate hidden test workbook' }
    $before = Read-Workbook
    $sheet.Range('A3').Value2 = [double]21
    Test-Change set_formula $formula conflict $before
    $before = Read-Workbook
    $sheet.Range('A1').Font.Italic = $true
    Test-Change set_formula $formula conflict $before
    Test-Change set_formula $formula
    $body = ConvertFrom-Json -InputObject (Read-Workbook).content
    if ($body.cells[3].formula -cne $formula.formula -or $body.cells[3].value -ne 31 -or $sheet.Range('A4').Value2 -ne 31) { throw 'Formula mismatch' }
    Test-Change set_formulas @{sheet='费用'; range='D2:D3'; formulas=@(@('=A2*2'),@('=A3*2'))}
    if ($sheet.Range('D2').Value2 -ne 20 -or $sheet.Range('D3').Value2 -ne 42) { throw 'Grid mismatch' }
    Test-Change format_range @{sheet='费用';range='D2:D3';align='center';color='#223344';size=14;wrap=$true}
    Test-Change clear_range @{sheet='费用'; range='D2:D3'}
    if ($null -ne $sheet.Range('D2').Value2 -or $sheet.Range('D3').HasFormula -or
        $sheet.Range('D2').Font.Color -ne 0x443322 -or !$sheet.Range('D3').WrapText -or
        $sheet.Range('D2').HorizontalAlignment -ne -4108) { throw 'Clear or style mismatch' }
    Test-Change set_values @{sheet='费用'; range='B1:C2'; values=@(@('=1+2','0123'),@($true,8.5))}
    if ($sheet.Range('B1').HasFormula -or $sheet.Range('B1').Value2 -cne '=1+2' -or
        $sheet.Range('C1').Value2 -cne '0123' -or $sheet.Range('B2').Value2 -ne $true -or $sheet.Range('C2').Value2 -ne 8.5) { throw 'Incorrect literal types' }
    Test-Change set_values @{sheet='费用'; range='C1'; values=@(,@($null))}
    if ($null -ne $sheet.Range('C1').Value2) { throw 'Clear did not work' }
    Test-Change format_range @{sheet='费用'; range='A2:A4'; bold=$true; italic=$true; fill='#445599'; numberFormat='0.00'}
    $style = (Read-Workbook).details.lastFormat
    if (!$style.bold -or !$style.italic -or $style.numberFormat -ne '0.00' -or $style.fill -cne '#445599' -or
        !$sheet.Range('A3').Font.Bold -or $sheet.Range('A3').Interior.Color -ne 0x995544) { throw 'Formatting mismatch' }
    Test-Change set_column_width @{sheet='费用';range='A1:B1';width=22}
    Test-Change set_row_height @{sheet='费用';range='A2:A3';height=26}
    Test-Change set_vertical_alignment @{sheet='费用';range='A1';align='top'}
    Test-Change set_text_rotation @{sheet='费用';range='A1';degrees=35}
    Test-Change set_borders @{sheet='费用';range='A1:B3';style='grid';color='#123456'}
    Test-Change clear_fill @{sheet='费用';range='A2:A4'}
    if ($sheet.Range('A1').ColumnWidth -lt 21 -or $sheet.Range('A2').RowHeight -lt 25 -or
        $sheet.Range('A1').VerticalAlignment -ne -4160 -or $sheet.Range('A1').Orientation -ne 35 -or
        $sheet.Range('A1').Borders.Item(7).Color -ne 0x563412 -or
        $sheet.Range('A3').Interior.Pattern -ne -4142) { throw 'Layout mismatch' }
    Test-Change auto_fit_columns @{sheet='费用';range='A1:B3'}
    Test-Change auto_fit_rows @{sheet='费用';range='A1:B3'}
    Test-Change set_values @{sheet='费用';range='E1:F3';values=@(@('Name','Value'),@('a',1),@('b',2))}
    $snap=Read-Workbook
    $summary=Call-Provider @{revision=$snap.revision} 'summarize_range'
    $formulas=Call-Provider @{revision=$snap.revision} 'list_formulas'
    $found=Call-Provider @{revision=$snap.revision;query='Name'} 'find_cells'
    if (($summary.items | Where-Object column -eq 'F').sum -ne 3 -or
        $formulas.items[0].address -ne 'A4' -or $found.items[0].address -ne 'E1') { throw 'Range analysis mismatch' }
    $sheet.Range('E2').EntireRow.Hidden=$true
    Test-Change sort_range @{sheet='费用';range='E1:F3';column=2;order='descending';header=$true} protected
    Test-Change auto_fit_rows @{sheet='费用';range='E1:F3'} protected
    $sheet.Range('E2').EntireRow.Hidden=$false
    $sheet.Range('F1').EntireColumn.Hidden=$true
    Test-Change set_column_width @{sheet='费用';range='E1:F1';width=10} protected
    $sheet.Range('F1').EntireColumn.Hidden=$false
    Test-Change sort_range @{sheet='费用';range='E1:F3';column=2;order='descending';header=$true}
    if ($sheet.Range('E2').Value2 -cne 'b' -or $sheet.Range('F3').Value2 -ne 1) { throw 'Sort mismatch' }
    Test-Change set_formula @{sheet='费用'; range='A4'; formula='=INDIRECT(A2)'} invalid
    Test-Change set_values @{sheet='费用'; range='B1:C2'; values=@(,@('wrong size'))} invalid
    Test-Change format_range @{sheet='费用'; range='B1'; bold=$true; path='unsupported'} invalid
    $before = Read-Workbook
    [void]$sheet.Range('B1:C2').Select()
    Test-Change set_formula $formula conflict $before
    $body = ConvertFrom-Json -InputObject (Read-Workbook).content
    if ($body.range -ne 'B1:C2' -or $body.cells.Count -ne 3 -or $body.cells[0].formula -or $body.cells[0].value -ne '=1+2') { throw 'Wrong selected range' }
    Test-Change set_formula $formula invalid
    [void]$sheet.Range('A1:P100').Select()
    if ((Read-Workbook).kind -ne 'tooLarge') { throw 'Large selection accepted' }
    [void]$sheet.Range('A1').Select()
    $sheet.Range('A5:B5').Merge()
    Test-Change format_range @{sheet='费用'; range='A5'; italic=$true} protected
    $sheet.Protect()
    Test-Change set_formula $formula protected
    $sheet.Unprotect()
    $second = $book.Worksheets.Add()
    $second.Range('A1').Value2 = 'Second'
    if ((Read-Workbook).details.sheet -ne $second.Name) { throw 'Sheet did not change' }
    Test-Change set_formula $formula invalid
    if ($sheet.Range('A4').Value2 -ne 31 -or $book.Saved) { throw 'Unexpected change to workbook' }
    $end = Call-Provider @{action='disconnect'; id=$binding.id}
    if ($end.kind -ne 'disconnected' -or (Read-Workbook).kind -ne 'unavailable') { throw 'Disconnect mismatch' }
} catch {
    [Console]::WriteLine($_.Exception.Message)
    [Console]::WriteLine($_.ScriptStackTrace)
    $failed = $true
} finally {
    if ($proc -and !$proc.HasExited) {
        $proc.StandardInput.Close()
        if (!$proc.WaitForExit(4000)) { $proc.Kill() }
    }
    if ($other) { $other.Close($false) }
    if ($book) { $book.Close($false) }
    if ($excel -and !$excel.Workbooks.Count) { $excel.Quit() }
}
if ($failed) { exit 1 }
