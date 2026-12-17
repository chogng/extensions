# Attach once. Never launch Excel, switch workbooks, change selection or save.
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)

function Send-Result($result) {
    [Console]::WriteLine((ConvertTo-Json -InputObject $result -Depth 8 -Compress))
}

function Convert-Color($rgb) {
    return [Convert]::ToInt32($rgb.Substring(5,2)+$rgb.Substring(3,2)+$rgb.Substring(1,2),16)
}
function Format-Color($color) {
    if ($null -ne $color -and $color -isnot [DBNull]) {
        return '#{0:X2}{1:X2}{2:X2}' -f ($color -band 255), (($color -shr 8) -band 255), (($color -shr 16) -band 255)
    }
}
function Get-Style($range) {
    $color = $range.Interior.Color
    $fill = $null
    if ($null -ne $color -and $range.Interior.Pattern -eq 1) {
        $fill = Format-Color $color
    }
    return @{range=$range.Address($false, $false); bold=$range.Font.Bold; italic=$range.Font.Italic;
        color=(Format-Color $range.Font.Color); size=$range.Font.Size; wrap=$range.WrapText
        align=(@{'-4131'='left';'-4108'='center';'-4152'='right'}[[string]$range.HorizontalAlignment])
        fill=$fill; numberFormat=$range.NumberFormat; width=$range.ColumnWidth; height=$range.RowHeight
        rotation=$range.Orientation; vertical=(@{'-4160'='top';'-4108'='center';'-4107'='bottom'}[[string]$range.VerticalAlignment])}
}

function Get-View {
    if ($book.Windows.Count -ne 1 -or $book.ActiveSheet.Type -ne -4167) { return $null }
    $sheet = $book.ActiveSheet
    $selection = $book.Windows.Item(1).RangeSelection
    if ($selection.Areas.Count -ne 1 -or ![object]::ReferenceEquals($selection.Worksheet, $sheet)) { return $null }
    $range = $selection
    if ($range.CountLarge -eq 1) {
        # Include surrounding data and some space to append rows or totals.
        $row = [int]$selection.Row
        $col = [int]$selection.Column
        $range = $sheet.Range($sheet.Cells.Item([Math]::Max(1,$row-15),[Math]::Max(1,$col-7)),
            $sheet.Cells.Item([Math]::Min(1048576,[Math]::Max(32,$row+16)),[Math]::Min(16384,[Math]::Max(16,$col+8))))
    }
    if ($range.CountLarge -gt 1024) { return @{large=$true} }
    $address = $range.Address($false,$false)
    # Excel's XML Spreadsheet export covers formulas, cached results and styles
    # in one COM call. A formatting-only change must invalidate the revision.
    $xml = [string]$range.Value(11)
    if ($xml.Length -gt 2097152) { return @{large=$true} }
    $hash = [Security.Cryptography.SHA256]::Create()
    try {
        $text = $book.Name + '|' + $sheet.Name + '|' + $address + '|' + $xml
        $stamp = [Convert]::ToBase64String($hash.ComputeHash([Text.Encoding]::UTF8.GetBytes($text)))
    } finally { $hash.Dispose() }
    return @{range=$range; address=$address; sheet=$sheet; stamp=$stamp}
}

function Read-View($view) {
    $range = $view.range
    $values = $range.Value2
    $formulas = $range.Formula
    $rows = $range.Rows.Count
    $cols = $range.Columns.Count
    $firstRow = $range.Row
    $firstCol = $range.Column
    $cells = [Collections.Generic.List[object]]::new()
    for ($j=1; $j -le $cols; $j++) {
        $column = ''
        for ($n=$firstCol+$j-1; $n -gt 0; $n=[Math]::Floor(($n-1)/26)) {
            $column = [char][int](65 + (($n-1) % 26)) + $column
        }
        for ($i=1; $i -le $rows; $i++) {
            if ($rows * $cols -eq 1) { $value=$values; $expr=$formulas }
            else { $value=$values[$i,$j]; $expr=$formulas[$i,$j] }
            if ($null -eq $value -and !$expr) { continue }
            $cell = [ordered]@{address=$column + ($firstRow+$i-1); value=$value}
            if ($expr -is [string] -and $expr.StartsWith('=') -and
                ($value -cne $expr -or $range.Item($i,$j).HasFormula)) { $cell.formula = $expr }
            if ($value -is [int]) { $cell.value = [string]$range.Item($i,$j).Text }
            $cells.Add($cell)
        }
    }
    $details = @{sheet=[string]$view.sheet.Name; range=$view.address; style=(Get-Style $range);
        readOnly=[bool]$book.ReadOnly; protected=[bool]$view.sheet.ProtectContents;
        sheetCount=$book.Worksheets.Count; worksheets=@()}
    for ($i=1; $i -le [Math]::Min(50,$details.sheetCount); $i++) {
        $item = $book.Worksheets.Item($i)
        if ($item.Visible -eq -1) { $details.worksheets += [string]$item.Name }
    }
    if ($lastFormat -and $lastFormat.sheet -ceq $view.sheet.Name) {
        $details.lastFormat = Get-Style $view.sheet.Range([string]$lastFormat.range)
    }
    $body = [ordered]@{sheet=$details.sheet; range=$view.address; cells=$cells}
    return @{kind='text'; content=(ConvertTo-Json -InputObject $body -Depth 5 -Compress); details=$details; stamp=$view.stamp}
}

function Set-Grid($target, $rows, $formulas) {
    $matrix = [object[,]]::new($target.Rows.Count,$target.Columns.Count)
    for ($i=0; $i -lt $rows.Count; $i++) {
        for ($j=0; $j -lt $rows[$i].Count; $j++) {
            $value = $rows[$i][$j]
            if ($formulas) {
                $matrix[$i,$j] = [string]$value
                continue
            }
            # Even a string starting with "=" must remain literal.
            if ($value -is [string]) { $value = "'" + $value }
            elseif ($null -ne $value -and $value -isnot [bool]) { $value = [double]$value }
            $matrix[$i,$j] = $value
        }
    }
    if ($matrix.Length -eq 1) { $matrix = $matrix[0,0] }
    if ($formulas) { $target.Formula = $matrix }
    else { $target.Value2 = $matrix }
}

# Mixed ranges can report only the first row's or column's visibility.
function Test-HiddenRows($range) {
    foreach ($row in $range.Rows) {
        if ($row.EntireRow.Hidden -ne $false) { return $true }
    }
    return $false
}

function Test-HiddenColumns($range) {
    foreach ($column in $range.Columns) {
        if ($column.EntireColumn.Hidden -ne $false) { return $true }
    }
    return $false
}

function Invoke-Change($request, $view) {
    if ($request.action -ne 'apply' -or $lastStamp -cne $request.stamp -or
        $view.stamp -cne $request.stamp -or ![object]::ReferenceEquals($view.sheet,$lastSheet)) { return 'conflict' }
    $spec = $request.input
    if ($spec.sheet -cne $view.sheet.Name) { return 'invalid' }
    $target = $view.sheet.Range([string]$spec.range)
    $inside = $excel.Intersect($view.range,$target)
    if (!$inside -or $inside.CountLarge -ne $target.CountLarge) { return 'invalid' }
    if ($book.ReadOnly -or $view.sheet.ProtectContents -or $target.MergeCells -ne $false -or
        $target.HasArray -ne $false -or $target.HasSpill -ne $false) { return 'protected' }
    # Excel tables may propagate an edit to an entire calculated column.
    foreach ($table in $view.sheet.ListObjects) {
        if ($excel.Intersect($table.Range,$target)) { return 'protected' }
    }
    if (![object]::ReferenceEquals($excel.ActiveWorkbook,$book)) { return 'inactive' }
    switch -Exact ($request.name) {
        { $_ -in 'setColumnWidth','setRowHeight','autoFitColumns','autoFitRows' } {
            # Never unhide rows or columns when resizing a partially hidden view.
            if ($request.name -in 'setColumnWidth','autoFitColumns') {
                if (Test-HiddenColumns $target) { return 'protected' }
                if ($request.name -eq 'setColumnWidth') { $target.ColumnWidth = [double]$spec.width }
                else { [void]$target.Columns.AutoFit() }
            } else {
                if (Test-HiddenRows $target) { return 'protected' }
                if ($request.name -eq 'setRowHeight') { $target.RowHeight = [double]$spec.height }
                else { [void]$target.Rows.AutoFit() }
            }
            $script:lastFormat = $spec
        }
        'sortRange' {
            if ((Test-HiddenRows $target) -or (Test-HiddenColumns $target) -or
                $view.sheet.FilterMode) { return 'protected' }
            $key = $target.Cells.Item((1 + [int]$spec.header),[int]$spec.column)
            $order = if ($spec.order -eq 'ascending') { 1 } else { 2 }
            $header = if ($spec.header) { 1 } else { 2 }
            $skip = [Type]::Missing
            [void]$target.Sort($key,$order,$skip,$skip,$skip,$skip,$skip,$header,$skip,$false,1)
        }
        'setBorders' {
            $edges = @(7,8,9,10)
            if ($spec.style -eq 'grid') {
                if ($target.Columns.Count -gt 1) { $edges += 11 }
                if ($target.Rows.Count -gt 1) { $edges += 12 }
            }
            foreach ($edge in $edges) {
                $border = $target.Borders.Item($edge)
                $border.LineStyle = 1
                $border.Weight = 2
                $border.Color = Convert-Color $spec.color
            }
            $script:lastFormat = $spec
        }
        'clearFill' {
            $target.Interior.Pattern = -4142
            $script:lastFormat = $spec
        }
        'setTextRotation' {
            $target.Orientation = [int]$spec.degrees
            $script:lastFormat = $spec
        }
        'setVerticalAlignment' {
            $target.VerticalAlignment = @{top=-4160;center=-4108;bottom=-4107}[$spec.align]
            $script:lastFormat = $spec
        }
        'setValues' { Set-Grid $target $spec.values $false }
        'clearRange' { [void]$target.ClearContents() }
        'setFormulas' {
            # A mixed number format may include cells formatted as literal text.
            if ($target.NumberFormat -is [DBNull] -or !$target.NumberFormat -or $target.NumberFormat -eq '@') { return 'protected' }
            Set-Grid $target $spec.formulas $true
        }
        'setFormula' {
            if ($target.NumberFormat -eq '@') { return 'protected' }
            $target.Formula = [string]$spec.formula
        }
        'format' {
            if ($null -ne $spec.bold) { $target.Font.Bold = [bool]$spec.bold }
            if ($null -ne $spec.italic) { $target.Font.Italic = [bool]$spec.italic }
            if ($spec.numberFormat) { $target.NumberFormat = [string]$spec.numberFormat }
            if ($spec.fill) { $target.Interior.Color = Convert-Color $spec.fill }
            if ($spec.color) { $target.Font.Color = Convert-Color $spec.color }
            if ($spec.size) { $target.Font.Size = [double]$spec.size }
            if ($null -ne $spec.wrap) { $target.WrapText = [bool]$spec.wrap }
            if ($spec.align) { $target.HorizontalAlignment = @{left=-4131;center=-4108;right=-4152}[$spec.align] }
            $script:lastFormat = $spec
        }
        default { return 'invalid' }
    }
    return 'applied'
}

try {
    $excel = [Runtime.InteropServices.Marshal]::GetActiveObject('Excel.Application')
    $book = $excel.ActiveWorkbook
    if (!$book -or !$book.Windows.Count) { throw 'unavailable' }
    Send-Result @{kind='document'; name=[string]$book.Name}
    while ($null -ne ($line = [Console]::ReadLine())) {
        $request = ConvertFrom-Json -InputObject $line
        if (!$book.Windows.Count) { throw 'closed' }
        try {
            $view = Get-View
            if (!$view) { Send-Result @{kind='invalid'} }
            elseif ($view.large) { Send-Result @{kind='tooLarge'} }
            elseif ($request.action -eq 'read') {
                $body = Read-View $view
                $lastStamp = $view.stamp
                $lastSheet = $view.sheet
                Send-Result $body
            } else {
                $kind = Invoke-Change $request $view
                $lastStamp = $null
                Send-Result @{kind=$kind}
            }
        } catch { Send-Result @{kind='failed'} }
    }
} catch { Send-Result @{kind='unavailable'} }
