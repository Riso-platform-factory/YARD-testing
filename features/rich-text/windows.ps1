. (Join-Path $PSScriptRoot "../../scripts/tour-case.ps1")

function Test-TourNativeEvidence {
    if ($Name -ne 'rich-text-links-smoke') { return }
    $null = Wait-Observation 'ordered linked rich text native children' {
        $rows = [Collections.Generic.List[object]]::new()
        $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
        function Add-RichNode($Node, $Parent) {
            $id = $rows.Count
            $value = ''
            $pattern = Get-Pattern $Node ([System.Windows.Automation.ValuePattern]::Pattern)
            if ($pattern) { $value = $pattern.Current.Value }
            $rows.Add(@{id=$id; parent=$Parent; role=$Node.Current.ControlType.ProgrammaticName; name=$Node.Current.Name; value=$value})
            $child = $walker.GetFirstChild($Node)
            while ($child) { Add-RichNode $child $id; $child = $walker.GetNextSibling($child) }
        }
        Add-RichNode $script:yardWindow $null
        $path = Join-Path $caseDir linked-tree.json
        ConvertTo-Json -InputObject @($rows.ToArray()) -Depth 6 | Set-Content $path -Encoding UTF8
        & python (Join-Path $PSScriptRoot checks.py) $path
        if ($LASTEXITCODE -eq 0) { $true }
    }
}
