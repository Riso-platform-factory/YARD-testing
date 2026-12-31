. (Join-Path $PSScriptRoot "../../scripts/tour-case.ps1")

function Invoke-TourCheckpoint([string]$Stage) {
    $null = Wait-Observation "reveal checkpoint $Stage" {
        Capture "reveal-$Stage" $script:yardWindow
        $pixels = Save-CaptionPixels (Join-Path $caseDir "reveal-$Stage.png")
        & python (Join-Path $PSScriptRoot '../../scripts/reveal-checks.py') virtual-list $Stage $caseDir $pixels $tesseract
        if ($LASTEXITCODE -eq 0) { $true }
    }
}
