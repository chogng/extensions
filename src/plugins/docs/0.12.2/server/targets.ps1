# Resolve only explicit names or full paths. Never fall back to ActiveDocument.
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
function Find-WordDocument([string]$target) {
    $instances = @(Get-Process -Name WINWORD -ErrorAction SilentlyContinue)
    if (!$instances.Count) { return @{state='closed'} }
    if ($instances.Count -ne 1) { return @{state='unknown'} }
    try {
        $app = [Runtime.InteropServices.Marshal]::GetActiveObject('Word.Application')
        if ($app.ProtectedViewWindows.Count) { return @{state='unknown'} }
        $byPath = [IO.Path]::IsPathRooted($target)
        if ($byPath) { $target = [IO.Path]::GetFullPath($target) }
        $match = $null
        foreach ($candidate in $app.Documents) {
            $name = if ($byPath) { [string]$candidate.FullName } else { [string]$candidate.Name }
            if (![string]::Equals($name, $target, [StringComparison]::OrdinalIgnoreCase)) { continue }
            if ($null -ne $match) { return @{state='ambiguous'} }
            $match = $candidate
        }
        if ($null -eq $match) { return @{state='closed'} }
        return @{state='live'; document=$match}
    } catch { return @{state='unknown'} }
}
