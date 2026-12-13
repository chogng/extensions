# Minimal PowerPoint object model for the isolated Windows worker test.
function New-Collection {
    $collection = [pscustomobject]@{ Count=0; Items=@() }
    Add-Member -InputObject $collection -MemberType ScriptMethod -Name Item -Value {
        param($number)
        return $this.Items[$number - 1]
    }
    return $collection
}
$slides = New-Collection
Add-Member -InputObject $slides -MemberType ScriptMethod -Name Add -Value {
    param($index, $layout)
    if ($layout -ne 12 -or $index -ne $this.Count+1) { throw 'Expected append with blank layout' }
    $shapes = New-Collection
    Add-Member -InputObject $shapes -MemberType ScriptMethod -Name AddTextbox -Value {
        param($orientation, $left, $top, $width, $height)
        if ($orientation -ne 1) { throw 'Expected horizontal orientation' }
        $range = [pscustomobject]@{
            Text=''
            Font=[pscustomobject]@{Name=''; Size=0; Bold=0; Italic=0; Color=[pscustomobject]@{RGB=0}}
        }
        Add-Member -InputObject $range -MemberType ScriptMethod -Name Characters -Value {
            param($start, $length)
            if ($start -ne 1 -or $length -ne $this.Text.Length) { throw 'Expected the whole test title' }
            return $this
        }
        $this.Count++
        $box = [pscustomobject]@{
            Id=($this.Count+10); Type=17; Left=$left; Top=$top; Width=$width; Height=$height
            HasTextFrame=-1; TextFrame=[pscustomobject]@{AutoSize=1;WordWrap=0;TextRange=$range;HasText=-1}
        }
        $this.Items += $box
        return $box
    }
    $item = [pscustomobject]@{
        SlideID=($index+255); SlideShowTransition=[pscustomobject]@{Hidden=0}; Shapes=$shapes
    }
    $this.Count++
    $this.Items += $item
    return $item
}
$app = [pscustomobject]@{
    ActivePresentation=[pscustomobject]@{
        Name='Mock.pptx'; ReadOnly=$false; Slides=$slides
        PageSetup=[pscustomobject]@{SlideWidth=960; SlideHeight=540}
    }
}
Add-Member -InputObject $app -MemberType ScriptMethod -Name StartNewUndoEntry -Value {}
Add-Member -InputObject $app.ActivePresentation -MemberType ScriptProperty -Name Windows -Value {
    $state = [IO.File]::ReadAllText('mock-state.txt')
    $this.ReadOnly = $state -eq 'read-only'
    if ($state -eq 'switched') { $app.ActivePresentation = $null }
    if ($state -eq 'changed') { $this.Slides.Item(1).Shapes.Item(1).TextFrame.TextRange.Font.Size = 18 }
    return [pscustomobject]@{Count=1}
}
