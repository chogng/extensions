# Each worker pins the exact object chosen by the first explicit read.
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
function Send-Result($result) {
    [Console]::WriteLine((ConvertTo-Json -InputObject $result -Depth 8 -Compress))
}
function Get-BodyText {
    $range = $doc.Content
    if ($range.End -gt 524289) { return $null }
    $text = [string]$range.Text
    if ($text.EndsWith([string][char]13)) { $text = $text.Substring(0, $text.Length - 1) }
    return $text.Replace([char]13, [char]10)
}
function Get-WordStamp {
    # Word generates fresh editing-session IDs on each export, even for two
    # identical reads. Keep actual revision elements, formatting and comments.
    $xml = $doc.Content.WordOpenXML
    $xml = $xml -creplace '<w:rsids>[\s\S]*?</w:rsids>| w:rsid\w*="[0-9A-Fa-f]+"', ''
    $stream = [Security.Cryptography.SHA256]::Create()
    try {
        $bytes = [Text.Encoding]::UTF8.GetBytes($xml + [string]$doc.TrackRevisions)
        return [Convert]::ToBase64String($stream.ComputeHash($bytes))
    } finally { $stream.Dispose() }
}
function Get-Preview([string]$text) {
    $length = [Math]::Min(120, $text.Length)
    if ($length -and [char]::IsHighSurrogate($text[$length-1])) { $length-- }
    return $text.Substring(0, $length).TrimEnd([char]13)
}
function Get-Details {
    $details = @{
        paragraphCount=$doc.Paragraphs.Count; tracking=[bool]$doc.TrackRevisions; tables=$doc.Tables.Count; images=$doc.InlineShapes.Count
        commentCount=$doc.Comments.Count; revisionCount=$doc.Revisions.Count; sectionCount=$doc.Sections.Count
        comments=@(); revisions=@(); sections=@(); paragraphs=@()
    }
    for ($i=1; $i -le [Math]::Min(20, $details.commentCount); $i++) {
        $item = $doc.Comments.Item($i)
        $details.comments += @{index=$i; text=(Get-Preview $item.Range.Text); target=(Get-Preview $item.Scope.Text)}
    }
    for ($i=1; $i -le [Math]::Min(20, $details.revisionCount); $i++) {
        $item = $doc.Revisions.Item($i)
        $details.revisions += @{index=$i; type=[int]$item.Type; text=(Get-Preview $item.Range.Text)}
    }
    for ($i=1; $i -le [Math]::Min(5, $details.sectionCount); $i++) {
        $section = $doc.Sections.Item($i)
        $part = @{index=$i}
        if ($section.Headers.Item(1).Exists) { $part.header = Get-Preview $section.Headers.Item(1).Range.Text }
        if ($section.Footers.Item(1).Exists) { $part.footer = Get-Preview $section.Footers.Item(1).Range.Text }
        $details.sections += $part
    }
    $count = [Math]::Min(12, $doc.Paragraphs.Count)
    for ($i=1; $i -le $count; $i++) {
        $p = $doc.Paragraphs.Item($i)
        $font = $p.Range.Font
        $details.paragraphs += @{index=$i; style=[string]$p.Style.NameLocal; font=[string]$font.Name;
            size=$font.Size; bold=$font.Bold; italic=$font.Italic; underline=$font.Underline; color=$font.Color
            align=$p.Alignment; spaceBefore=$p.SpaceBefore; spaceAfter=$p.SpaceAfter; leftIndent=$p.LeftIndent
            firstLineIndent=$p.FirstLineIndent; pageBreakBefore=$p.PageBreakBefore; keepTogether=$p.KeepTogether
            keepWithNext=$p.KeepWithNext; highlight=$p.Range.HighlightColorIndex}
    }
    return $details
}
function Test-ComplexRange($range) {
    return ($range.Fields.Count -or $range.InlineShapes.Count -or $range.ContentControls.Count -or
        $range.Information(44) -or $range.Information(45) -or $range.OMaths.Count)
}
function Invoke-TextEdit($request, $text) {
    $changes = @($request.changes)
    $ranges = @()
    foreach ($change in $changes) {
        $range = $doc.Range([int]$change.start, [int]$change.end)
        $old = $text.Substring($change.start, ($change.end - $change.start))
        if (($change.start -eq $change.end -and $range.End -ne ($doc.Content.End - 1)) -or
            ![string]::Equals([string]$range.Text, $old, [StringComparison]::Ordinal) -or
            (Test-ComplexRange $range)) { return 'protected' }
        $ranges += $range
    }
    if (![string]::Equals((Get-BodyText), $text, [StringComparison]::Ordinal)) { return 'conflict' }
    for ($i = $changes.Count - 1; $i -ge 0; $i--) {
        $change = $changes[$i]
        $next = ([string]$change.text).Replace([char]10, [char]13)
        if ($change.start -eq $change.end -and $text.Length) { $next = [char]13 + $next }
        $ranges[$i].Text = $next
    }
    return 'applied'
}
function Get-AppendRange {
    $end = $doc.Content.End - 1
    $at = $doc.Range($end, $end)
    if ($end -gt 0 -and $doc.Paragraphs.Last.Range.Text -ne [string][char]13) {
        $at.InsertBefore([string][char]13)
        $at.Collapse(0)
    }
    return $at
}
function Add-EmbeddedImage($spec) {
    $bytes = [Convert]::FromBase64String($spec.png)
    if ($bytes.Length -lt 33) { return 'invalid' }
    foreach ($offset in 16,20) {
        $dimension = [BitConverter]::ToUInt32([byte[]]$bytes[($offset+3)..$offset], 0)
        if (!$dimension -or $dimension -gt 4096) { return 'invalid' }
    }
    $file = [IO.Path]::Combine([IO.Path]::GetTempPath(), [guid]::NewGuid().ToString() + '.png')
    $stream = [IO.File]::Open($file, [IO.FileMode]::CreateNew)
    try {
        try { $stream.Write($bytes, 0, $bytes.Length) } finally { $stream.Dispose() }
        $shape = $doc.InlineShapes.AddPicture($file, $false, $true, (Get-AppendRange))
        $shape.LockAspectRatio = -1
        $shape.Width = [single]$spec.width
        return 'applied'
    } finally { [IO.File]::Delete($file) }
}
function Invoke-TableChange($name, $spec) {
    if ($name -eq 'insertTable') {
        $rows = $spec.rows
        $table = $doc.Tables.Add((Get-AppendRange), $rows.Count, $rows[0].Count)
        $table.Borders.Enable = 1
        for ($i=0; $i -lt $rows.Count; $i++) {
            for ($j=0; $j -lt $rows[$i].Count; $j++) {
                $table.Cell(($i+1), ($j+1)).Range.Text = [string]$rows[$i][$j]
            }
        }
        return 'applied'
    }
    if ($spec.table -gt $doc.Tables.Count) { return 'invalid' }
    $table = $doc.Tables.Item([int]$spec.table)
    if (!$table.Uniform -or $table.Tables.Count -or $table.NestingLevel -ne 1) { return 'protected' }
    if ($spec.row -gt $table.Rows.Count -or $spec.column -gt $table.Columns.Count) { return 'invalid' }
    if ($name -eq 'setTableHeader') {
        $table.Rows.Item(1).HeadingFormat = -[int]$spec.enabled
    } elseif ($name -eq 'shadeCell') {
        $rgb = $spec.color
        $table.Cell([int]$spec.row, [int]$spec.column).Shading.BackgroundPatternColor = [Convert]::ToInt32(
            $rgb.Substring(5,2)+$rgb.Substring(3,2)+$rgb.Substring(1,2),16)
    } elseif ($name -eq 'setCell') {
        $range = $table.Cell([int]$spec.row, [int]$spec.column).Range
        if ($range.Paragraphs.Count -ne 1 -or $range.Comments.Count -or (Test-ComplexRange $range)) { return 'protected' }
        $range.Text = [string]$spec.text
    } elseif ($name -eq 'addRow') { [void]$table.Rows.Add() }
    elseif ($name -eq 'addColumn') { [void]$table.Columns.Add() }
    elseif ($name -eq 'deleteRow' -or $name -eq 'deleteColumn') {
        if ($name -eq 'deleteRow') {
            if ($table.Rows.Count -le 1) { return 'protected' }
            $item = $table.Rows.Item([int]$spec.row)
        } else {
            if ($table.Columns.Count -le 1) { return 'protected' }
            $item = $table.Columns.Item([int]$spec.column)
        }
        foreach ($cell in $item.Cells) {
            if ($cell.Range.Comments.Count -or (Test-ComplexRange $cell.Range)) { return 'protected' }
        }
        $item.Delete()
    } else { return 'invalid' }
    return 'applied'
}
function Invoke-WordOperation($request) {
    $spec = $request.input
    $name = $request.name
    if ($null -ne $spec.target) {
        $target = $doc.Range([int]$spec.start, [int]$spec.end)
        if (![string]::Equals([string]$target.Text, $spec.target, [StringComparison]::Ordinal) -or
            (Test-ComplexRange $target)) { return 'protected' }
    }
    switch -Exact ($name) {
        'format' {
            $font = $target.Font
            if ($null -ne $spec.font) { $font.Name = $spec.font }
            if ($null -ne $spec.size) { $font.Size = [single]$spec.size }
            if ($null -ne $spec.bold) { $font.Bold = -[int]$spec.bold }
            if ($null -ne $spec.italic) { $font.Italic = -[int]$spec.italic }
            if ($null -ne $spec.underline) { $font.Underline = [int]$spec.underline }
            if ($spec.color) {
                $rgb = $spec.color
                $font.Color = [Convert]::ToInt32($rgb.Substring(5,2)+$rgb.Substring(3,2)+$rgb.Substring(1,2),16)
            }
        }
        'insertParagraph' {
            $range = $target.Paragraphs.Item(1).Range
            if ($range.Tables.Count -or $range.Comments.Count -or (Test-ComplexRange $range) -or
                ([string]$range.Text).Contains([char]12)) { return 'protected' }
            if ($spec.position -eq 'before') {
                $range.Collapse(1)
                $range.InsertBefore($spec.text + [char]13)
            } else {
                $at = $range.End - 1
                $doc.Range($at,$at).InsertAfter([string][char]13 + $spec.text)
            }
        }
        'formatParagraph' {
            $p = $target.Paragraphs.Item(1)
            if ($spec.align) { $p.Alignment = @{left=0;center=1;right=2;justify=3}[$spec.align] }
            if ($null -ne $spec.spaceBefore) { $p.SpaceBefore = [single]$spec.spaceBefore }
            if ($null -ne $spec.spaceAfter) { $p.SpaceAfter = [single]$spec.spaceAfter }
            if ($null -ne $spec.leftIndent) { $p.LeftIndent = [single]$spec.leftIndent }
            if ($null -ne $spec.firstLineIndent) { $p.FirstLineIndent = [single]$spec.firstLineIndent }
        }
        'setPagination' {
            $p = $target.Paragraphs.Item(1)
            if ($null -ne $spec.pageBreakBefore) { $p.PageBreakBefore = -[int]$spec.pageBreakBefore }
            if ($null -ne $spec.keepTogether) { $p.KeepTogether = -[int]$spec.keepTogether }
            if ($null -ne $spec.keepWithNext) { $p.KeepWithNext = -[int]$spec.keepWithNext }
        }
        'highlightText' {
            $target.HighlightColorIndex = @{none=0;cyan=3;green=4;pink=5;yellow=7}[$spec.color]
        }
        'style' { $target.Paragraphs.Item(1).Style = $doc.Styles.Item((-1 - [int]$spec.level)) }
        'comment' { [void]$doc.Comments.Add($target, [string]$spec.text) }
        'deleteComment' {
            if ($spec.index -gt $doc.Comments.Count) { return 'invalid' }
            $doc.Comments.Item([int]$spec.index).Delete()
        }
        'trackChanges' { $doc.TrackRevisions = [bool]$spec.enabled }
        'suggest' {
            $before = $doc.TrackRevisions
            try {
                $doc.TrackRevisions = $true
                $target.Text = [string]$spec.text
            } finally { $doc.TrackRevisions = $before }
        }
        { $_ -in 'acceptRevision','rejectRevision' } {
            if ($spec.index -gt $doc.Revisions.Count) { return 'invalid' }
            $item = $doc.Revisions.Item([int]$spec.index)
            if ($name -eq 'acceptRevision') { $item.Accept() } else { $item.Reject() }
        }
        { $_ -in 'header','footer' } {
            if ($spec.section -gt $doc.Sections.Count) { return 'invalid' }
            $section = $doc.Sections.Item([int]$spec.section)
            $part = if ($name -eq 'header') { $section.Headers.Item(1) } else { $section.Footers.Item(1) }
            if ($spec.section -gt 1 -and $part.LinkToPrevious) { return 'protected' }
            if ($spec.section -lt $doc.Sections.Count) {
                $next = $doc.Sections.Item(($spec.section + 1))
                if (($name -eq 'header' -and $next.Headers.Item(1).LinkToPrevious) -or
                    ($name -eq 'footer' -and $next.Footers.Item(1).LinkToPrevious)) { return 'protected' }
            }
            if ($part.Exists -and ($part.Shapes.Count -or $part.Range.Tables.Count -or
                $part.Range.Paragraphs.Count -ne 1 -or $part.Range.Comments.Count -or
                (Test-ComplexRange $part.Range))) { return 'protected' }
            $part.Range.Text = [string]$spec.text
        }
        'insertImage' { return Add-EmbeddedImage $spec }
        default { return Invoke-TableChange $name $spec }
    }
    return 'applied'
}
function Invoke-DocumentEdit($request, $text) {
    if (![string]::Equals($text, $request.expected, [StringComparison]::Ordinal) -or
        (Get-WordStamp) -cne $request.stamp) { return 'conflict' }
    if ($doc.ReadOnly -or $doc.ProtectionType -ne -1) { return 'protected' }
    if (($doc.TrackRevisions -or $doc.Revisions.Count) -and
        $request.name -notin 'trackChanges','acceptRevision','rejectRevision','comment','deleteComment','suggest') {
        return 'protected'
    }
    $undo = $word.UndoRecord
    if ($undo.IsRecordingCustomRecord) { return 'busy' }
    $undo.StartCustomRecord('Ash')
    try {
        if ($request.action -eq 'edit') { return Invoke-TextEdit $request $text }
        return Invoke-WordOperation $request
    } finally { $undo.EndCustomRecord() }
}
try {
    $selection = ConvertFrom-Json -InputObject ([Console]::ReadLine())
    $resolved = Find-WordDocument $selection.document
    if ($resolved.state -ne 'live') { Send-Result @{kind=$resolved.state}; return }
    $doc = $resolved.document
    $word = $doc.Application
    $identity = [string]$doc.FullName
    if (!$doc -or !$doc.Windows.Count) { throw 'unavailable' }
    Send-Result @{kind='document'; name=[string]$doc.Name}
    while ($null -ne ($line = [Console]::ReadLine())) {
        $request = ConvertFrom-Json -InputObject $line
        if (!$doc.Windows.Count -or $doc.FullName -cne $identity) { throw 'closed' }
        $text = Get-BodyText
        if ($null -eq $text) { Send-Result @{kind='tooLarge'} }
        elseif ($request.action -eq 'read') {
            $details = Get-Details
            if ($lastFormat) {
                $r = $doc.Range([int]$lastFormat.start, [int]$lastFormat.end)
                if ([string]::Equals($r.Text, $lastFormat.target, [StringComparison]::Ordinal)) {
                    $font = $r.Font
                    $details.lastFormat = @{start=$r.Start; end=$r.End; font=[string]$font.Name; size=$font.Size;
                        color=$font.Color; bold=$font.Bold; italic=$font.Italic; underline=$font.Underline}
                }
                $lastFormat = $null
            }
            Send-Result @{kind='text'; content=$text; details=$details; stamp=(Get-WordStamp)}
        } elseif ($request.action -in 'edit','apply') {
            try {
                $result = Invoke-DocumentEdit $request $text
                if ($result -eq 'applied' -and $request.name -eq 'format') { $lastFormat = $request.input }
                Send-Result @{kind=$result}
            } catch { Send-Result @{kind='failed'} }
        }
    }
} catch { Send-Result @{kind='unavailable'} }
