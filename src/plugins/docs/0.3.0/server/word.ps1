# Keep a single document reference for this worker's entire lifetime.
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
function Reply($result) {
    [Console]::WriteLine((ConvertTo-Json -InputObject $result -Compress))
}
function Body {
    $range = $doc.Content
    if ($range.End -gt 524289) { return $null }
    $text = [string]$range.Text
    if ($text.EndsWith([string][char]13)) { $text = $text.Substring(0, $text.Length - 1) }
    return $text.Replace([char]13, [char]10)
}
function Edit($request, $text) {
    if (![string]::Equals($text, $request.expected, [StringComparison]::Ordinal)) { return 'conflict' }
    if (![object]::ReferenceEquals($word.ActiveDocument, $doc)) { return 'inactive' }
    if ($doc.ReadOnly -or $doc.ProtectionType -ne -1 -or $doc.TrackRevisions -or $doc.Revisions.Count) { return 'protected' }
    $changes = @($request.changes)
    $ranges = @()
    foreach ($change in $changes) {
        $range = $doc.Range([int]$change.start, [int]$change.end)
        $old = $text.Substring($change.start, ($change.end - $change.start))
        if (($change.start -eq $change.end -and $range.End -ne ($doc.Content.End - 1)) -or
            ![string]::Equals([string]$range.Text, $old, [StringComparison]::Ordinal) -or
            $range.Fields.Count -or $range.InlineShapes.Count -or $range.ContentControls.Count -or
            $range.Information(44) -or $range.Information(45)) { return 'protected' }
        $ranges += $range
    }
    if (![string]::Equals((Body), $text, [StringComparison]::Ordinal)) { return 'conflict' }
    if (![object]::ReferenceEquals($word.ActiveDocument, $doc)) { return 'inactive' }
    $undo = $word.UndoRecord
    if ($undo.IsRecordingCustomRecord) { return 'busy' }
    $undo.StartCustomRecord('Docs')
    try {
        for ($i = $changes.Count - 1; $i -ge 0; $i--) {
            $change = $changes[$i]
            $next = ([string]$change.text).Replace([char]10, [char]13)
            if ($change.start -eq $change.end -and $text.Length) { $next = [char]13 + $next }
            $ranges[$i].Text = $next
        }
    } finally { $undo.EndCustomRecord() }
    return 'applied'
}
try {
    $word = [Runtime.InteropServices.Marshal]::GetActiveObject('Word.Application')
    $doc = $word.ActiveDocument
    if (!$doc -or !$doc.Windows.Count) { throw 'unavailable' }
    Reply @{kind='document'; name=[string]$doc.Name}
    while ($null -ne ($line = [Console]::ReadLine())) {
        $request = ConvertFrom-Json -InputObject $line
        if (!$doc.Windows.Count) { throw 'closed' }
        $text = Body
        if ($null -eq $text) { Reply @{kind='tooLarge'} }
        elseif ($request.action -eq 'read') { Reply @{kind='text'; content=$text} }
        elseif ($request.action -eq 'edit') {
            try { Reply @{kind=(Edit $request $text)} } catch { Reply @{kind='failed'} }
        }
    }
} catch { Reply @{kind='unavailable'} }
