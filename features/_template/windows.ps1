# Fill in each case's actions and assertions. The frame supplies the selected feature manifest.
function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        Start-Yard $feature.tour $Name
        throw 'Add behavior and evidence checks here.'
    })
}
