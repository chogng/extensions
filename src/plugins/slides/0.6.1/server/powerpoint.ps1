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
            shapeCount=$n; textShapes=@(); objects=@()
            followMaster=[bool]$slide.FollowMasterBackground
        }
        if (!$entry.followMaster -and $slide.Background.Fill.Type -eq 1) {
            $entry.backgroundBgr = $slide.Background.Fill.ForeColor.RGB
        }
        for ($j = 1; $j -le $n; $j++) {
            $shape = $slide.Shapes.Item($j)
            $appearance = [ordered]@{rotation=$shape.Rotation; zOrder=$shape.ZOrderPosition; type=$shape.Type}
            if ($shape.Type -in 1,17) {
                if ($shape.Fill.Type -eq 1 -and $shape.Fill.Visible -ne 0) { $appearance.fillBgr = $shape.Fill.ForeColor.RGB }
                if ($shape.Line.Visible -eq -1) {
                    $appearance.lineBgr = $shape.Line.ForeColor.RGB
                    $appearance.weight = $shape.Line.Weight
                }
            }
            $range = Get-TextRange $shape
            if (!$range) {
                $item = [ordered]@{
                    shapeId=$shape.Id; left=$shape.Left; top=$shape.Top
                    width=$shape.Width; height=$shape.Height
                }
                $item += $appearance
                if ($shape.Type -eq 1) { $item.autoShape = $shape.AutoShapeType }
                if ($shape.HasTable -eq -1) {
                    $table = $shape.Table
                    $item.rowCount = $table.Rows.Count
                    $item.columnCount = $table.Columns.Count
                    if ($item.rowCount -le 30 -and $item.columnCount -le 12) {
                        $item.rows = @()
                        $item.fillsBgr = @()
                        for ($r=1; $r -le $item.rowCount; $r++) {
                            $row = @()
                            $fills = @()
                            for ($c=1; $c -le $item.columnCount; $c++) {
                                $cell = $table.Cell($r,$c).Shape
                                $row += [string]$cell.TextFrame.TextRange.Text
                                if ($cell.Fill.Type -eq 1) { $fills += $cell.Fill.ForeColor.RGB }
                                else { $fills += $null }
                            }
                            $item.rows += ,$row
                            $item.fillsBgr += ,$fills
                        }
                    }
                }
                $entry.objects += $item
                continue
            }
            if ($range.Length -gt 524288) { return }
            $font = $range.Font
            $appearance.bullets = $range.ParagraphFormat.Bullet.Visible
            $entry.textShapes += $appearance + [ordered]@{
                shapeId=$shape.Id; text=[string]$range.Text; left=$shape.Left; top=$shape.Top
                width=$shape.Width; height=$shape.Height; font=[string]$font.Name
                align=$range.ParagraphFormat.Alignment; size=$font.Size; bold=$font.Bold; italic=$font.Italic; colorBgr=$font.Color.RGB
            }
        }
        [void]$buffer.Append((ConvertTo-Json -InputObject $entry -Compress -Depth 6)).Append([char]10)
        if ($buffer.Length -gt 524288) { return }
    }
    $details = [ordered]@{slideCount=$count; shapeCount=$total; width=$width; height=$height; readOnly=[bool]$deck.ReadOnly}
    # The provider hashes the text together with this stamp. Recompute both before edits.
    return @{kind='text'; content=$buffer.ToString(); details=$details; stamp=(ConvertTo-Json -InputObject $details -Compress)}
}

function Convert-Color($rgb) {
    return [Convert]::ToInt32($rgb.Substring(5,2)+$rgb.Substring(3,2)+$rgb.Substring(1,2),16)
}

function Set-Solid($fill, $color) {
    $fill.Visible = -1
    [void]$fill.Solid()
    $fill.ForeColor.RGB = Convert-Color $color
}

function Set-TextStyle($range, $spec) {
    $font = $range.Font
    if ($null -ne $spec.bold) { $font.Bold = -[int]$spec.bold }
    if ($null -ne $spec.italic) { $font.Italic = -[int]$spec.italic }
    if ($spec.size) { $font.Size = [single]$spec.size }
    if ($spec.font) { $font.Name = [string]$spec.font }
    if ($spec.color) { $font.Color.RGB = Convert-Color $spec.color }
    if ($spec.align) { $range.ParagraphFormat.Alignment = @{left=1;center=2;right=3}[$spec.align] }
}

function Add-Box($slide, $left, $top, $width, $height, $text, $size, $style) {
    $box = $slide.Shapes.AddTextbox(1, [single]$left, [single]$top, [single]$width, [single]$height)
    $frame = $box.TextFrame
    $frame.AutoSize = 0
    $frame.WordWrap = -1
    $frame.TextRange.Text = $text.Replace([char]10, [char]13)
    $frame.TextRange.Font.Size = [single]$size
    if ($style) { Set-TextStyle $frame.TextRange $style }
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
    if ($request.name -in 'addSlide','addBlankSlide') {
        $added = [int][bool]$spec.title + [int][bool]$spec.body
        if ($info.slideCount -ge 300 -or $info.shapeCount + $added -gt 512) { return 'tooLarge' }
        [void]$app.StartNewUndoEntry()
        $slide = $deck.Slides.Add(($info.slideCount + 1), 12)
        if ($request.name -eq 'addBlankSlide') { return 'applied' }
        Add-Box $slide ($width * 0.06) ($height * 0.06) ($width * 0.88) ($height * 0.18) $spec.title 32
        if ($spec.body) {
            Add-Box $slide ($width * 0.06) ($height * 0.27) ($width * 0.88) ($height * 0.66) $spec.body 20
        }
        return 'applied'
    }
    if ($spec.slide -lt 1 -or $spec.slide -gt $info.slideCount) { return 'invalid' }
    $slide = $deck.Slides.Item([int]$spec.slide)
    if ($spec.left + $spec.width -gt $width -or $spec.top + $spec.height -gt $height) { return 'invalid' }
    if ($request.name -in 'addTextBox','addShape','addTable','addImage' -and $info.shapeCount -ge 512) { return 'tooLarge' }
    switch -Exact ($request.name) {
        'duplicateSlide' {
            if ($info.slideCount -ge 300 -or $info.shapeCount + $slide.Shapes.Count -gt 512) { return 'tooLarge' }
            [void]$app.StartNewUndoEntry()
            [void]$slide.Duplicate()
            return 'applied'
        }
        'restoreMasterBackground' {
            [void]$app.StartNewUndoEntry()
            $slide.FollowMasterBackground = -1
            return 'applied'
        }
        'moveSlide' {
            if ($spec.position -gt $info.slideCount) { return 'invalid' }
            [void]$app.StartNewUndoEntry()
            [void]$slide.MoveTo([int]$spec.position)
            return 'applied'
        }
        'setSlideHidden' {
            [void]$app.StartNewUndoEntry()
            $slide.SlideShowTransition.Hidden = -[int]$spec.hidden
            return 'applied'
        }
        'setBackground' {
            [void]$app.StartNewUndoEntry()
            $slide.FollowMasterBackground = 0
            Set-Solid $slide.Background.Fill $spec.color
            return 'applied'
        }
        'addTextBox' {
            [void]$app.StartNewUndoEntry()
            Add-Box $slide $spec.left $spec.top $spec.width $spec.height $spec.text 18 $spec
            return 'applied'
        }
        'addImage' {
            # The provider validates the PNG dimensions and passes bytes, never a user path.
            $bytes = [Convert]::FromBase64String($spec.png)
            $w = [BitConverter]::ToUInt32([byte[]]$bytes[19..16],0)
            $h = [BitConverter]::ToUInt32([byte[]]$bytes[23..20],0)
            $scale = [Math]::Min(([double]$spec.width/$w),([double]$spec.height/$h))
            $left = $spec.left + ($spec.width - $scale*$w)/2
            $top = $spec.top + ($spec.height - $scale*$h)/2
            $file = [IO.Path]::Combine([IO.Path]::GetTempPath(), [guid]::NewGuid().ToString() + '.png')
            $stream = [IO.File]::Open($file, [IO.FileMode]::CreateNew)
            try {
                try { $stream.Write($bytes,0,$bytes.Length) } finally { $stream.Dispose() }
                [void]$app.StartNewUndoEntry()
                [void]$slide.Shapes.AddPicture($file,0,-1,$left,$top,($scale*$w),($scale*$h))
            } finally { [IO.File]::Delete($file) }
            return 'applied'
        }
        'addShape' {
            $type = @{rectangle=1;roundedRectangle=5;ellipse=9;triangle=7;rightArrow=33}[$spec.shape]
            [void]$app.StartNewUndoEntry()
            $shape = $slide.Shapes.AddShape($type,$spec.left,$spec.top,$spec.width,$spec.height)
            Set-Solid $shape.Fill $spec.fill
            if ($spec.line) {
                $shape.Line.Visible = -1
                $shape.Line.ForeColor.RGB = Convert-Color $spec.line
            } else { $shape.Line.Visible = 0 }
            return 'applied'
        }
        'addTable' {
            $rows = $spec.rows
            [void]$app.StartNewUndoEntry()
            $shape = $slide.Shapes.AddTable($rows.Count,$rows[0].Count,$spec.left,$spec.top,$spec.width,$spec.height)
            $table = $shape.Table
            for ($r=0; $r -lt $rows.Count; $r++) {
                for ($c=0; $c -lt $rows[$r].Count; $c++) {
                    $cell = $table.Cell(($r+1),($c+1)).Shape
                    $cell.TextFrame.TextRange.Text = [string]$rows[$r][$c]
                    if (!$r -and $spec.headerFill) { Set-Solid $cell.Fill $spec.headerFill }
                }
            }
            return 'applied'
        }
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
    if ($request.name -eq 'setShapeOrder') {
        $direction = @{front=0;back=1;forward=2;backward=3}[$spec.order]
        [void]$app.StartNewUndoEntry()
        [void]$selected.ZOrder($direction)
        return 'applied'
    }
    if ($request.name -eq 'rotateShape') {
        if ($selected.Type -notin 1,13,17) { return 'protected' }
        [void]$app.StartNewUndoEntry()
        $selected.Rotation = [single]$spec.degrees
        return 'applied'
    }
    if ($request.name -in 'setShapeFill','setShapeLine') {
        if ($selected.Type -notin 1,17) { return 'protected' }
        [void]$app.StartNewUndoEntry()
        if ($request.name -eq 'setShapeFill') { Set-Solid $selected.Fill $spec.color }
        else {
            $selected.Line.Visible = -1
            $selected.Line.ForeColor.RGB = Convert-Color $spec.color
            $selected.Line.Weight = [single]$spec.weight
        }
        return 'applied'
    }
    if ($request.name -eq 'moveShape') {
        if ($selected.Type -notin 1,17 -or $selected.LockAspectRatio -eq -1) { return 'protected' }
        [void]$app.StartNewUndoEntry()
        $selected.Width = [single]$spec.width
        $selected.Height = [single]$spec.height
        $selected.Left = [single]$spec.left
        $selected.Top = [single]$spec.top
        return 'applied'
    }
    if ($request.name -in 'setTableCell','setTableCellFill') {
        if ($selected.HasTable -ne -1) { return 'invalid' }
        $table = $selected.Table
        if ($table.Rows.Count -gt 30 -or $table.Columns.Count -gt 12 -or
            $spec.row -gt $table.Rows.Count -or $spec.column -gt $table.Columns.Count) { return 'invalid' }
        $cell = $table.Cell([int]$spec.row,[int]$spec.column).Shape
        [void]$app.StartNewUndoEntry()
        if ($request.name -eq 'setTableCellFill') { Set-Solid $cell.Fill $spec.color }
        else { $cell.TextFrame.TextRange.Text = [string]$spec.text }
        return 'applied'
    }
    $range = Get-TextRange $selected
    if (!$range) { return 'protected' }
    switch -Exact ($request.name) {
        'setBullets' {
            [void]$app.StartNewUndoEntry()
            $range.ParagraphFormat.Bullet.Visible = -[int]$spec.enabled
            return 'applied'
        }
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
            Set-TextStyle $range $spec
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
