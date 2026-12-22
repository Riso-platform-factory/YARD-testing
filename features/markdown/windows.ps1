$markdownRoot = $PSScriptRoot
$markdownChecks = Join-Path $markdownRoot checks.py
function Invoke-MarkdownCheck {
    $previousPreference = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = & python -X utf8 $markdownChecks @args 2>&1
        $code = $LASTEXITCODE
    } finally { $ErrorActionPreference = $previousPreference }
    foreach ($line in $output) { Driver-Log ([string]$line) }
    if ($code -ne 0) { throw 'Markdown evidence check failed; see Python output above' }
}
function Write-MarkdownTree {
    $rows = [System.Collections.Generic.List[object]]::new()
    function Visit-MarkdownNode($element, $parent) {
        $id = $rows.Count
        $c = $element.Current
        $text = ''
        $tp = Get-Pattern $element ([System.Windows.Automation.TextPattern]::Pattern)
        if ($tp) { $text = $tp.DocumentRange.GetText(-1) }
        $vp = Get-Pattern $element ([System.Windows.Automation.ValuePattern]::Pattern)
        $value = if ($vp) { $vp.Current.Value } else { '' }
        $readOnly = if ($vp) { $vp.Current.IsReadOnly } else { $null }
        $properties = @{}
        foreach ($property in $element.GetSupportedProperties()) {
            if ($property.ProgrammaticName -match 'Heading|PositionInSet|SizeOfSet|ReadOnly|HelpText|AriaRole') {
                $properties[$property.ProgrammaticName] = [string]$element.GetCurrentPropertyValue($property)
            }
        }
        $rows.Add(@{id=$id; parent=$parent; role=$c.ControlType.ProgrammaticName; name=$c.Name; localized_role=$c.LocalizedControlType; text=$text; value=$value; read_only=$readOnly; focused=$c.HasKeyboardFocus; properties=$properties})
        $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
        $child = $walker.GetFirstChild($element)
        while ($child) {
            Visit-MarkdownNode $child $id
            $child = $walker.GetNextSibling($child)
        }
    }
    Visit-MarkdownNode $script:yardWindow $null
    $path = Join-Path $caseDir tree.json
    ConvertTo-Json -InputObject @($rows.ToArray()) -Depth 10 | Set-Content -Encoding UTF8 $path
}
function Get-MarkdownElement([string]$Name) {
    Wait-TourElement "Markdown $Name" @{Name=$Name}
}
function Close-MarkdownClean {
    Focus-Window $script:yardHandle
    [Windows.Forms.SendKeys]::SendWait('^+w')
    if (-not $script:app.WaitForExit(15000)) { throw 'Markdown window did not close' }
    if ($script:app.ExitCode -ne 0) { throw 'Markdown process failed' }
    $script:app.Dispose()
    $script:app=$null
    $script:yardWindow=$null
    $script:yardHandle=[IntPtr]::Zero
}
function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        $case = $Name.Substring('markdown-'.Length)
        $value = if ($case -in @('stream','large')) { $case } else { '1' }
        & python -X utf8 (Join-Path $markdownRoot '../i18n/checks.py') seed (Join-Path $caseDir home) en
        if ($LASTEXITCODE -ne 0) { throw 'Locale seed failed' }
        Start-Yard $feature.tour $value
        Trace 'markdown-tour-init'
        $doc = Get-MarkdownElement 'Markdown document'
        if ($case -in @('stream','large')) {
            $label = if ($case -eq 'stream') { 'Stream a reply' } else { 'Load 100 KB' }
            $button = Wait-TourElement 'Markdown action button' @{Name=$label; ControlType=[System.Windows.Automation.ControlType]::Button; IsOffscreen=$false}
            Click-Element $button
        }
        [void](Wait-Observation 'Markdown final native tree' {
            Write-MarkdownTree
            & python -X utf8 $markdownChecks tree (Join-Path $caseDir tree.json) $case
            if ($LASTEXITCODE -eq 0) { $true }
        })
        Capture render
        if ($case -in @('select-copy','copy-code','large')) {
            $doc = Get-MarkdownElement 'Markdown document'
            # Click the document's visible top edge, rather than its offscreen center.
            $box=$doc.Current.BoundingRectangle
            [DesktopInput]::Click([int]($box.X+10), [int]($box.Y+10))
            Focus-Window $script:yardHandle
            if ($case -eq 'copy-code') {
                $found=$false
                for ($i=0; $i -lt 150; $i++) {
                    [Windows.Forms.SendKeys]::SendWait('{TAB}')
                    $f=[System.Windows.Automation.AutomationElement]::FocusedElement
                    if ($f -and $f.Current.Name -ceq 'Copy code' -and $f.Current.ControlType -eq [System.Windows.Automation.ControlType]::Button) { $found=$true; break }
                }
                if (-not $found) { throw 'Copy code unreachable by Tab' }
                [Windows.Forms.SendKeys]::SendWait('{ENTER}')
            } else {
                [Windows.Forms.SendKeys]::SendWait('^a')
                [Windows.Forms.SendKeys]::SendWait('^c')
            }
            [void](Wait-Observation 'Markdown clipboard' {
                $text=[Windows.Forms.Clipboard]::GetText()
                [IO.File]::WriteAllText((Join-Path $caseDir clipboard.txt),$text)
                & python -X utf8 $markdownChecks clipboard (Join-Path $caseDir clipboard.txt) $case
                if ($LASTEXITCODE -eq 0) { $true }
            })
            [Windows.Forms.SendKeys]::SendWait('{ESC}')
            Capture escape
        }
        Close-MarkdownClean
        Invoke-MarkdownCheck trace $caseDir $case windows
    })
}
