# Explicit desktop integration test. Work only in a disposable presentation.
$ErrorActionPreference = 'Stop'
if (Get-Process -Name POWERPNT -ErrorAction SilentlyContinue) { throw 'PowerPoint is already in use' }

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
    [Console]::WriteLine("$tool $($arg.action) => $($result.kind)")
    return $result
}
function Read-Deck {
    $snapshot = Call-Provider @{} 'read_presentation'
    if ($snapshot.kind -ne 'text' -or $snapshot.next_offset) { throw 'Unexpected test snapshot' }
    return $snapshot
}

function Test-Change($tool, $fields, $expected='applied', $before=(Read-Deck)) {
    $result = Call-Provider (@{revision=$before.revision} + $fields) $tool
    if ($result.kind -ne $expected -or $result.saved) { throw "Expected $expected for $tool" }
}

try {
    $app = New-Object -ComObject PowerPoint.Application
    if ($app.Presentations.Count) { throw 'PowerPoint already has presentations' }
    $app.Visible = -1
    $deck = $app.Presentations.Add(-1)
    $deck.PageSetup.SlideWidth = 960
    $deck.PageSetup.SlideHeight = 540
    $slide = $deck.Slides.Add(1,12)
    $title = $slide.Shapes.AddTextbox(1,20,20,540,54)
    $title.TextFrame.TextRange.Text = '演示文稿'
    for ($i=0; $i -lt 20; $i++) {
        try { $attached = [Runtime.InteropServices.Marshal]::GetActiveObject('PowerPoint.Application') } catch {}
        if ($attached) { break }
        Start-Sleep -Milliseconds 300
    }
    if (!$attached -or ![object]::ReferenceEquals($attached.ActivePresentation,$deck)) { throw 'Cannot confirm test presentation' }
    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo.FileName = (Get-Command node.exe).Source
    $proc.StartInfo.WorkingDirectory = (Get-Location).Path
    $proc.StartInfo.Arguments = 'src/plugins/slides/0.5.0/server/provider.cjs'
    $proc.StartInfo.RedirectStandardInput = $true
    $proc.StartInfo.RedirectStandardOutput = $true
    $proc.StartInfo.StandardOutputEncoding = [Text.UTF8Encoding]::new($false)
    $proc.StartInfo.UseShellExecute = $false
    $proc.StartInfo.CreateNoWindow = $true
    [void]$proc.Start()
    $binding = Call-Provider @{action='connect'}
    if ($binding.kind -ne 'document' -or $binding.name -cne $deck.Name) { throw 'Unexpected presentation' }
    if ((Call-Provider @{action='bind';id=$binding.id}).kind -ne 'bound') { throw 'Binding failed' }
    $before = Read-Deck
    $title.TextFrame.TextRange.Text = '演示文稿测试'
    $target = @{slide=1; shapeId=$title.Id}
    Test-Change format_text ($target + @{bold=$true}) conflict $before
    Test-Change replace_text ($target + @{target='测试'; text='示例'})
    if ($title.TextFrame.TextRange.Text -cne '演示文稿示例') { throw 'Title mismatch' }

    Test-Change add_blank_slide @{}
    Test-Change set_background @{slide=2;color='#112233'}
    $frame = @{slide=2;left=30;top=120;width=360;height=140}
    Test-Change add_shape ($frame + @{shape='rectangle';fill='#336699'})
    $page = $deck.Slides.Item(2)
    $shape = $page.Shapes.Item(1)
    Test-Change move_shape @{slide=2;shapeId=$shape.Id;left=450;top=120;width=280;height=140}
    if ($shape.Left -ne 450 -or $shape.Fill.ForeColor.RGB -ne 0x996633) { throw 'Shape mismatch' }
    Test-Change add_text_box @{slide=2;left=30;top=20;width=520;height=50;text='销售';color='#FFFFFF';align='center';size=24}
    Test-Change add_table ($frame + @{rows=@(@('季度','金额'),@('Q1','10'));headerFill='#445566'})
    $table = $page.Shapes.Item(3)
    Test-Change set_table_cell @{slide=2;shapeId=$table.Id;row=2;column=2;text='12'}
    if ($table.Table.Cell(2,2).Shape.TextFrame.TextRange.Text -cne '12') { throw 'Cell mismatch' }
    Test-Change add_image @{slide=2;left=40;top=350;width=80;height=80;png='iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAIAAAB7QOjdAAAAD0lEQVR4nGNUzuxgYGAAAAUNARa/vdbBAAAAAElFTkSuQmCC'}
    if ([Math]::Abs($page.Shapes.Item(4).Height-40) -gt 0.1) { throw 'Image aspect mismatch' }
    Test-Change set_slide_hidden @{slide=2;hidden=$true}
    Test-Change move_slide @{slide=2;position=1}
    $first = ConvertFrom-Json -InputObject ((Read-Deck).content.Split([char]10)[0])
    if (!$first.hidden -or $first.slideId -ne $page.SlideID -or $first.backgroundBgr -ne 0x332211 -or
        $first.objects[1].rows[1][1] -cne '12' -or $deck.Saved) { throw 'Slide snapshot mismatch' }
    $selection = @{slide=1;shapeId=$shape.Id}
    Test-Change rotate_shape ($selection + @{degrees=25})
    Test-Change set_shape_fill ($selection + @{color='#123456'})
    Test-Change set_shape_line ($selection + @{color='#FEDCBA';weight=3})
    Test-Change set_shape_order ($selection + @{order='front'})
    Test-Change set_bullets @{slide=2;shapeId=$title.Id;enabled=$true}
    Test-Change set_table_cell_fill @{slide=1;shapeId=$table.Id;row=2;column=1;color='#334455'}
    Test-Change restore_master_background @{slide=1}
    Test-Change duplicate_slide @{slide=1}
    if ($shape.Rotation -ne 25 -or $shape.Fill.ForeColor.RGB -ne 0x563412 -or
        $shape.Line.Weight -ne 3 -or $shape.ZOrderPosition -ne 4 -or
        !$title.TextFrame.TextRange.ParagraphFormat.Bullet.Visible -or
        $table.Table.Cell(2,1).Shape.Fill.ForeColor.RGB -ne 0x554433 -or
        !$page.FollowMasterBackground -or $deck.Slides.Count -ne 3) { throw 'Layout mismatch' }
    if ((Call-Provider @{action='disconnect';id=$binding.id}).kind -ne 'disconnected') { throw 'Disconnect failed' }
} finally {
    if ($proc -and !$proc.HasExited) {
        $proc.StandardInput.Close()
        if (!$proc.WaitForExit(4000)) { $proc.Kill() }
    }
    if ($deck) {
        $deck.Saved = -1
        $deck.Close()
    }
    if ($app -and !$app.Presentations.Count) { $app.Quit() }
}
