# Minimal PowerPoint object model for the isolated Windows worker test.
function New-Collection {
    $collection = [pscustomobject]@{ Count=0; Items=@() }
    Add-Member -InputObject $collection -MemberType ScriptMethod -Name Item -Value {
        param($number)
        return $this.Items[$number - 1]
    }
    return $collection
}
function New-Fill {
    $fill = [pscustomobject]@{Type=0; Visible=-1; ForeColor=[pscustomobject]@{RGB=0}}
    Add-Member -InputObject $fill -MemberType ScriptMethod -Name Solid -Value { $this.Type=1 }
    return $fill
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
            Text=''; ParagraphFormat=[pscustomobject]@{Alignment=1;Bullet=@{Visible=0}}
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
    Add-Member -InputObject $shapes -MemberType ScriptMethod -Name AddShape -Value {
        param($kind,$left,$top,$width,$height)
        $this.Count++
        $shape = [pscustomobject]@{
            Id=($this.Count+10); Type=1; Rotation=0; Left=$left; Top=$top; Width=$width; Height=$height
            AutoShapeType=$kind; Fill=(New-Fill); Line=[pscustomobject]@{Visible=0;Weight=1;ForeColor=[pscustomobject]@{RGB=0}}
        }
        Add-Member -InputObject $shape -MemberType ScriptMethod -Name ZOrder -Value {
            param($direction)
            if ($direction -ne 0) { throw 'Expected bring to front' }
        }
        $this.Items += $shape
        return $shape
    }
    Add-Member -InputObject $shapes -MemberType ScriptMethod -Name AddPicture -Value {
        param($file,$link,$save,$left,$top,$width,$height)
        if ($link -ne 0 -or $save -ne -1 -or ![IO.File]::Exists($file)) { throw 'Expected embedded picture' }
        $shape = $this.AddShape(0,$left,$top,$width,$height)
        $shape.Type=13
        return $shape
    }
    Add-Member -InputObject $shapes -MemberType ScriptMethod -Name AddTable -Value {
        param($rows,$columns,$left,$top,$width,$height)
        $shape = $this.AddShape(0,$left,$top,$width,$height)
        $shape.Type=19
        $table = [pscustomobject]@{Rows=@{Count=$rows};Columns=@{Count=$columns};Cells=@{}}
        Add-Member -InputObject $table -MemberType ScriptMethod -Name Cell -Value {
            param($r,$c)
            $key = "$r,$c"
            if (!$this.Cells[$key]) {
                $this.Cells[$key] = @{Shape=@{Fill=(New-Fill);TextFrame=@{TextRange=@{Text=''}}}}
            }
            return $this.Cells[$key]
        }
        Add-Member -InputObject $shape -NotePropertyMembers @{HasTable=-1;Table=$table}
        return $shape
    }
    $item = [pscustomobject]@{
        FollowMasterBackground=-1; Background=@{Fill=(New-Fill)}
        SlideID=($index+255); SlideShowTransition=[pscustomobject]@{Hidden=0}; Shapes=$shapes
    }
    $this.Count++
    Add-Member -InputObject $item -MemberType ScriptMethod -Name MoveTo -Value {
        param($position)
        if ($slides.Count -ne 2 -or $slides.Item($position) -eq $this) { throw 'Expected a swap' }
        $slides.Items = @($slides.Items[1],$slides.Items[0])
    }
    Add-Member -InputObject $item -MemberType ScriptMethod -Name Duplicate -Value {
        if ($this.Shapes.Count) { throw 'Expected blank last slide' }
        return $slides.Add(($slides.Count+1),12)
    }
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
