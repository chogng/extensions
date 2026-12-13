# Keep the original presentation object for this binding's entire lifetime.
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
function Send-Result($result) {
    [Console]::WriteLine((ConvertTo-Json -InputObject $result -Depth 8 -Compress))
}

function Get-TextRange($shape) {
    if ($shape.HasTextFrame -ne -1 -or $shape.TextFrame.HasText -ne -1) { return }
    # Skip slide numbers, date, header and footer placeholders.
    if ($shape.Type -eq 14 -and $shape.PlaceholderFormat.Type -in 13,14,15,16) { return }
    # Keep PowerShell from enumerating a COM range returned through the pipeline.
    return ,$shape.TextFrame.TextRange
}

function Get-Snapshot {
    $count = $deck.Slides.Count
    if ($count -gt 300) { return }
    $width = $deck.PageSetup.SlideWidth
    $height = $deck.PageSetup.SlideHeight
    $total = 0
    $buffer = [Text.StringBuilder]::new()
    for ($i = 1; $i -le $count; $i++) {
        $slide = $deck.Slides.Item($i)
        $n = $slide.Shapes.Count
        $total += $n
        if ($total -gt 512) { return }
        $entry = [ordered]@{
            slide=$i; slideId=$slide.SlideID; hidden=([bool]$slide.SlideShowTransition.Hidden)
            shapeCount=$n; textShapes=@()
        }
        for ($j = 1; $j -le $n; $j++) {
            $shape = $slide.Shapes.Item($j)
            $range = Get-TextRange $shape
            if (!$range) { continue }
            if ($range.Length -gt 524288) { return }
            $font = $range.Font
            $entry.textShapes += [ordered]@{
                shapeId=$shape.Id; text=[string]$range.Text; left=$shape.Left; top=$shape.Top
                width=$shape.Width; height=$shape.Height; font=[string]$font.Name
                size=$font.Size; bold=$font.Bold; italic=$font.Italic; colorBgr=$font.Color.RGB
            }
        }
        [void]$buffer.Append((ConvertTo-Json -InputObject $entry -Compress -Depth 6)).Append([char]10)
        if ($buffer.Length -gt 524288) { return }
    }
    $details = [ordered]@{slideCount=$count; shapeCount=$total; width=$width; height=$height; readOnly=[bool]$deck.ReadOnly}
    # The provider hashes the text together with this stamp. Recompute both before edits.
    return @{kind='text'; content=$buffer.ToString(); details=$details; stamp=(ConvertTo-Json -InputObject $details -Compress)}
}

function Add-Box($slide, $left, $top, $width, $height, $text, $size) {
    $box = $slide.Shapes.AddTextbox(1, [single]$left, [single]$top, [single]$width, [single]$height)
    $frame = $box.TextFrame
    $frame.AutoSize = 0
    $frame.WordWrap = -1
    $frame.TextRange.Text = $text.Replace([char]10, [char]13)
    $frame.TextRange.Font.Size = [single]$size
}

function Invoke-Change($request, $snapshot) {
    if (![string]::Equals($request.expected, $snapshot.content, [StringComparison]::Ordinal) -or
        $snapshot.stamp -cne $request.stamp) { return 'conflict' }
    if (![object]::ReferenceEquals($app.ActivePresentation, $deck)) { return 'inactive' }
    if ($deck.ReadOnly) { return 'protected' }
    $spec = $request.input
    $info = $snapshot.details
    $width = $info.width
    $height = $info.height
    if ($request.name -eq 'addSlide') {
        if ($info.slideCount -ge 300 -or $info.shapeCount + 1 + [int][bool]$spec.body -gt 512) { return 'tooLarge' }
        [void]$app.StartNewUndoEntry()
        $slide = $deck.Slides.Add(($info.slideCount + 1), 12)
        Add-Box $slide ($width * 0.06) ($height * 0.06) ($width * 0.88) ($height * 0.18) $spec.title 32
        if ($spec.body) {
            Add-Box $slide ($width * 0.06) ($height * 0.27) ($width * 0.88) ($height * 0.66) $spec.body 20
        }
        return 'applied'
    }
    if ($spec.slide -lt 1 -or $spec.slide -gt $info.slideCount) { return 'invalid' }
    $slide = $deck.Slides.Item([int]$spec.slide)
    if ($request.name -eq 'addTextBox') {
        if ($info.shapeCount -ge 512) { return 'tooLarge' }
        if ($spec.left + $spec.width -gt $width -or $spec.top + $spec.height -gt $height) { return 'invalid' }
        [void]$app.StartNewUndoEntry()
        Add-Box $slide $spec.left $spec.top $spec.width $spec.height $spec.text 18
        return 'applied'
    }
    $selected = $null
    for ($j = 1; $j -le $slide.Shapes.Count; $j++) {
        $shape = $slide.Shapes.Item($j)
        if ($shape.Id -eq $spec.shapeId) {
            if ($selected) { return 'invalid' }
            $selected = $shape
        }
    }
    if (!$selected) { return 'invalid' }
    $range = Get-TextRange $selected
    if (!$range) { return 'protected' }
    switch -Exact ($request.name) {
        'replaceText' {
            $text = [string]$range.Text
            $start = $text.IndexOf($spec.target, [StringComparison]::Ordinal)
            if ($start -lt 0 -or $start -ne $text.LastIndexOf($spec.target, [StringComparison]::Ordinal)) { return 'invalid' }
            $target = $range.Characters(($start + 1), $spec.target.Length)
            if (![string]::Equals($target.Text, $spec.target, [StringComparison]::Ordinal)) { return 'protected' }
            [void]$app.StartNewUndoEntry()
            $target.Text = [string]$spec.text
        }
        'format' {
            [void]$app.StartNewUndoEntry()
            $font = $range.Font
            if ($null -ne $spec.bold) { $font.Bold = -[int]$spec.bold }
            if ($null -ne $spec.italic) { $font.Italic = -[int]$spec.italic }
            if ($spec.size) { $font.Size = [single]$spec.size }
            if ($spec.font) { $font.Name = [string]$spec.font }
            if ($spec.color) {
                $rgb = $spec.color
                $font.Color.RGB = [Convert]::ToInt32($rgb.Substring(5,2)+$rgb.Substring(3,2)+$rgb.Substring(1,2),16)
            }
        }
        default { return 'invalid' }
    }
    return 'applied'
}

try {
    $app = [Runtime.InteropServices.Marshal]::GetActiveObject('PowerPoint.Application')
    $deck = $app.ActivePresentation
    if (!$deck -or !$deck.Windows.Count) { throw 'unavailable' }
    Send-Result @{kind='document'; name=[string]$deck.Name}
    while ($null -ne ($line = [Console]::ReadLine())) {
        $request = ConvertFrom-Json -InputObject $line
        if (!$deck.Windows.Count) { throw 'closed' }
        $snapshot = Get-Snapshot
        if (!$snapshot) { Send-Result @{kind='tooLarge'} }
        elseif ($request.action -eq 'read') { Send-Result $snapshot }
        elseif ($request.action -eq 'apply') {
            try { Send-Result @{kind=(Invoke-Change $request $snapshot)} }
            catch { Send-Result @{kind='failed'} }
        } else { Send-Result @{kind='invalid'} }
    }
} catch { Send-Result @{kind='unavailable'} }
