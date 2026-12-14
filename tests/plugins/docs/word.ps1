$ProgressPreference='SilentlyContinue'
$ErrorActionPreference='Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
if (Get-Process -Name WINWORD -ErrorAction SilentlyContinue) { throw 'Skipping test because Word is already in use' }
function Call-Provider($arg, $tool='document_provider') {
    $script:seq++
    $msg = @{jsonrpc='2.0'; id=$script:seq; method='tools/call'; params=@{name=$tool; arguments=$arg}}
    if ($tool -ne 'document_provider') {
        $msg.params['_meta']=@{'ash/document'=$binding.id}
        if ($tool -ne 'edit_documents' -and !$arg.ContainsKey('document')) { $arg.document=$doc.Name }
    }
    $bytes = [Text.Encoding]::UTF8.GetBytes(($msg | ConvertTo-Json -Depth 10 -Compress) + [char]10)
    $proc.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
    $proc.StandardInput.BaseStream.Flush()
    $line = $proc.StandardOutput.ReadLineAsync()
    if (!$line.Wait(22000)) { throw 'Provider timed out' }
    $reply = ConvertFrom-Json -InputObject $line.Result
    if ($reply.error) { throw $reply.error.message }
    $result = ConvertFrom-Json -InputObject $reply.result.content[0].text
    [Console]::WriteLine("$($arg.action) => $($result.kind)")
    return $result
}
function Read-Test { Call-Provider @{} 'read_document' }
function Edit-Test($snap, $changes) { Call-Provider @{revision=$snap.revision;changes=@($changes)} 'batch_edit_text' }
function Test-Operation($name, $payload, $expected = 'applied') {
    $before=Read-Test
    if ($before.kind -ne 'text') { throw "Failed to read for $name" }
    $result=Call-Provider (@{revision=$before.revision} + $payload) $name
    [Console]::WriteLine("$name => $($result.kind)")
    if ($result.kind -ne $expected -or $result.saved) { throw "Unexpected result from $name" }
}
try {
    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo.FileName=(Get-Command node.exe).Source
    $proc.StartInfo.Arguments='src/plugins/docs/0.12.0/server/provider.cjs'
    $proc.StartInfo.RedirectStandardInput=$true
    $proc.StartInfo.RedirectStandardOutput=$true
    $proc.StartInfo.StandardOutputEncoding=[Text.UTF8Encoding]::new($false)
    $proc.StartInfo.UseShellExecute=$false
    $proc.StartInfo.CreateNoWindow=$true
    [void]$proc.Start()
    $info=Call-Provider @{action='describe'}
    if (!$info.available -or $info.kind -ne 'provider' -or $info.id) { throw 'Word should be available without a document' }
    if (Get-Process -Name WINWORD -ErrorAction SilentlyContinue) { throw 'Discovery started Word' }
    $binding=Call-Provider @{action='connect'}
    if ($binding.kind -ne 'application' -or $binding.name) { throw 'Connection selected a document' }
    if ((Call-Provider @{action='bind';id=$binding.id}).kind -ne 'bound') { throw 'Binding failed' }
    if (Get-Process -Name WINWORD -ErrorAction SilentlyContinue) { throw 'Binding started Word' }
    $word=New-Object -ComObject Word.Application
    if ($word.Documents.Count) { throw 'Word already has documents' }
    $word.Visible=$false
    $doc=$word.Documents.Add()
    $doc.Content.Text="Hello Docs 123`r第二段"
    $attached=$null
    for ($j=0;$j -lt 15;$j++) {
        try { $attached=[Runtime.InteropServices.Marshal]::GetActiveObject('Word.Application') } catch {}
        if ($attached) { break }
        Start-Sleep -Milliseconds 300
    }
    if (!$attached -or ![object]::ReferenceEquals($attached.ActiveDocument,$doc)) { throw 'Cannot confirm test doc through COM' }
    $snap=Read-Test
    if ($snap.content -cne "Hello Docs 123`n第二段") { throw 'initial read mismatch' }
    [Console]::WriteLine('Read matches unsaved main body')
    $replace = @{start=6;end=10;text='Word'}
    $other=$word.Documents.Add()
    $other.Content.Text='Temporary second document'
    $again=Read-Test
    if ($again.content -cne $snap.content) { throw 'Binding changed' }
    $background=Edit-Test $again $replace
    if ($background.kind -ne 'applied' -or $other.Content.Text.Trim() -ne 'Temporary second document' -or
        $word.ActiveDocument.Name -ne $other.Name) { throw 'Background write targeted the wrong document' }
    $first=Read-Test
    $second=Call-Provider @{document=$other.Name} 'read_document'
    $batch=Call-Provider @{edits=@(
        @{document=$doc.Name;revision=$first.revision;target='Word';text='Docs'},
        @{document=$other.Name;revision=$second.revision;target='Temporary';text='Updated'}
    )} 'edit_documents'
    if ($batch.results.Count -ne 2 -or $batch.results[0].kind -ne 'applied' -or
        $batch.results[1].kind -ne 'applied' -or $other.Content.Text.Trim() -ne 'Updated second document' -or
        $doc.Content.Text -notlike 'Hello Docs*') { throw 'Batch target mismatch' }
    [Console]::WriteLine('Background selection and two-document batch verified')
    $doc.Activate()
    $snap=Read-Test
    $edit=Edit-Test $snap $replace
    $fresh=Read-Test
    if ($edit.kind -ne 'applied' -or $fresh.content -cne "Hello Word 123`n第二段") { throw 'Replacement mismatch' }
    $append=Edit-Test $fresh @{start=$fresh.content.Length; end=$fresh.content.Length; text='third'}
    $fresh=Read-Test
    if ($append.kind -ne 'applied' -or $fresh.content -cne "Hello Word 123`n第二段`nthird") { throw 'Append mismatch' }
    $doc.Content.Text='Hello Docs modified'
    $conflict=Edit-Test $fresh $replace
    if ($conflict.kind -ne 'conflict') { throw 'Stale write allowed' }
    $doc.TrackRevisions=$true
    $snap=Read-Test
    $protected=Edit-Test $snap $replace
    if ($protected.kind -ne 'protected') { throw 'Tracked document was edited' }
    $doc.TrackRevisions=$false
    $doc.Content.Text="甲乙丙丁`rHello"
    $snap=Read-Test
    $batch=Edit-Test $snap @(@{start=1;end=3;text='中间替换'},@{start=5;end=10;text='World'},@{start=10;end=10;text='尾段'})
    $check=Read-Test
    if ($batch.kind -ne 'applied' -or $check.content -cne "甲中间替换丁`nWorld`n尾段") { throw 'Batch mismatch' }
    [void]$doc.Undo()
    if ((Read-Test).content -cne $snap.content) { throw 'Undo mismatch' }
    $doc.Content.Text=('z' * 29999) + [char]::ConvertFromUtf32(128512) + '中文'
    $first=Read-Test
    $second=Call-Provider @{offset=$first.next_offset;revision=$first.revision} 'read_document'
    if (!$first.more -or $second.more -or ($first.content + $second.content) -cne $doc.Content.Text.TrimEnd([char]13)) { throw 'Paging failed' }
    $doc.Content.Text="Hello Docs 123`r第二段"
    $snapshot=Read-Test
    $doc.Range(1,2).Font.Bold=-1
    $stale=Call-Provider @{revision=$snapshot.revision;target='Docs';bold=$true} 'format_text'
    if ($stale.kind -ne 'conflict') { throw 'Missed format-only change' }
    Test-Operation format_text @{target='Docs';bold='yes'} invalid
    Test-Operation format_text @{target='Docs';bold=$true;path='not allowed'} invalid
    Test-Operation format_text @{target='Docs';bold=$true;italic=$true;underline=$true;color='#125598';font='Arial';size=14}
    $styled=Read-Test
    if ($styled.details.lastFormat.bold -ne -1 -or $doc.Range(6,10).Font.Color -ne 9983250 -or
        $doc.Range(6,10).Font.Size -ne 14) { throw 'Wrong font' }
    Test-Operation set_paragraph_style @{target='Hello';level=1}
    if ($doc.Paragraphs.Item(1).OutlineLevel -ne 1) { throw 'Heading style not applied' }
    Test-Operation format_paragraph @{target='Hello';align='center';spaceAfter=12;leftIndent=9}
    Test-Operation set_pagination @{target='Hello';keepTogether=$true;pageBreakBefore=$false}
    Test-Operation highlight_text @{target='Docs';color='yellow'}
    Test-Operation insert_paragraph @{target='Hello';position='after';text='middle'}
    Test-Operation insert_paragraph @{target='middle';position='before';text='first'}
    $snap=Read-Test
    $stats=Call-Provider @{revision=$snap.revision} 'document_statistics'
    $found=Call-Provider @{revision=$snap.revision;query='middle'} 'find_text'
    $lines=Call-Provider @{revision=$snap.revision} 'list_paragraphs'
    if ($stats.items[0].paragraphs -ne 4 -or $found.items[0].start -ne $lines.items[2].start -or
        $lines.items[2].preview -cne 'middle') { throw 'Body query mismatch' }
    if ($snap.content -cne "Hello Docs 123`nfirst`nmiddle`n第二段" -or
        $doc.Paragraphs.Item(1).Alignment -ne 1 -or $doc.Range(6,10).HighlightColorIndex -ne 7 -or
        !$doc.Paragraphs.Item(1).KeepTogether) { throw 'Wrong paragraph formatting or insertion' }
    Test-Operation set_header @{section=1;text='Header'}
    Test-Operation set_footer @{section=1;text='Footer'}
    Test-Operation add_comment @{target='Docs';text='Check'}
    $review=Read-Test
    if ($review.details.comments[0].text -ne 'Check' -or $review.details.comments[0].target -ne 'Docs') { throw 'Comment mismatch' }
    Test-Operation delete_comment @{index=1}
    Test-Operation track_changes @{enabled=$true}
    if (!$doc.TrackRevisions -or $doc.Comments.Count) { throw 'Tracking/comment mismatch' }
    Test-Operation track_changes @{enabled=$false}
    Test-Operation suggest_edit @{target='123';text='XYZ'}
    if ($doc.Revisions.Count -ne 2 -or $doc.TrackRevisions) { throw 'Suggestion did not preserve tracking' }
    Test-Operation reject_revision @{index=1}
    Test-Operation accept_revision @{index=1}
    if ($doc.Revisions.Count) { throw 'Revision count mismatch' }
    Test-Operation insert_table @{rows=@(@('A','B'),@('C','D'))}
    Test-Operation set_cell @{table=1;row=2;column=1;text='Changed'}
    Test-Operation set_table_header @{table=1;enabled=$true}
    Test-Operation shade_cell @{table=1;row=1;column=2;color='#123456'}
    if (!$doc.Tables.Item(1).Rows.Item(1).HeadingFormat -or
        $doc.Tables.Item(1).Cell(1,2).Shading.BackgroundPatternColor -ne 0x563412) { throw 'Wrong table style' }
    Test-Operation add_row @{table=1}
    Test-Operation add_column @{table=1}
    Test-Operation delete_row @{table=1;row=3}
    Test-Operation delete_column @{table=1;column=3}
    Test-Operation insert_image @{png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=';width=16}
    $final=Read-Test
    if ($doc.Tables.Item(1).Cell(2,1).Range.Text.TrimEnd([char]7,[char]13) -ne 'Changed' -or
        $doc.Tables.Item(1).Rows.Count -ne 2 -or $doc.Tables.Item(1).Columns.Count -ne 2 -or
        $final.details.sections[0].header -ne 'Header' -or $final.details.sections[0].footer -ne 'Footer' -or
        $final.details.images -ne 1 -or $doc.Saved) { throw 'Final Word content mismatch' }
    $end=Call-Provider @{action='disconnect';id=$binding.id}
    $lost=Read-Test
    if ($end.kind -ne 'disconnected' -or $lost.kind -ne 'unavailable') { throw 'Disconnect mismatch' }
} catch {
    [Console]::WriteLine($_.Exception.Message)
    [Console]::WriteLine($_.ScriptStackTrace)
    $failed=$true
} finally {
    if ($proc -and !$proc.HasExited) {
        $proc.StandardInput.Close()
        if (!$proc.WaitForExit(4000)) { $proc.Kill() }
    }
    if ($other) { $other.Close(0) }
    if ($doc) { $doc.Close(0) }
    if ($word -and $word.Documents.Count -eq 0) { $noSave=0; $word.Quit([ref]$noSave) }
    [Console]::WriteLine('Test cleanup finished')
}
if ($failed) {exit 1}
