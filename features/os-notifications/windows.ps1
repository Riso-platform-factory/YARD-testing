function Notify-Trace {
    Trace notification --field extension=notification_tour @args
}

function Assert-ToastRegistration {
    $registration = Get-ItemProperty -LiteralPath $yardRegistrationPath
    if ($registration.DisplayName -cne 'yard') { throw "Registered display name is '$($registration.DisplayName)'" }
    Driver-Log "AppUserModelId $yardId registered as yard after posting"
}

function Post-Toast([string]$Label, [string]$Tag, [int]$Count, [string]$Title, [string]$Body, [switch]$Mouse) {
    Click-Yard $Label -Mouse:$Mouse
    if ($Mouse) {
        try { Trace button-click --field id=post --minimum $Count --timeout 2 }
        catch {
            if ($_.Exception.Message -notlike 'Expected * button-click *') { throw }
            Driver-Log "Mouse click for '$Label' did not produce the expected button-click trace; retrying once."
            Click-Yard $Label -Mouse
            Trace button-click --field id=post --minimum $Count --timeout 2
        }
    }
    $actionCount = if ($Tag -eq 'message') { 2 } else { 0 }
    Notify-Trace --field "tag=$Tag" --field kind=show --message posted --event-field "title=$Title" --event-field "actions=$actionCount" --minimum $Count
    $history = Wait-ToastHistory $yardId $Title $Body "post-$Count"
    if ($Count -eq 1) { Assert-ToastRegistration }
    return ,$history
}

function Check-Response([string]$Tag, [string]$Action) {
    Trace notification-response --field extension=notification_tour --field "tag=$Tag" --field "action=$Action" --message handled
    $response = if ($Action) { $Action } else { 'body' }
    Focus-Window ([IntPtr]$script:yardWindow.Current.NativeWindowHandle)
    Read-Card "card-$response" @("last response: $response, tag $Tag")
}

function Start-AwayWindow {
    $code = 'Add-Type -AssemblyName System.Windows.Forms; $form = New-Object Windows.Forms.Form; $form.Text = "YARD focus test"; $form.TopMost = $true; $form.ShowDialog()'
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($code))
    $script:other = Start-Process (Join-Path $PSHOME powershell.exe) -ArgumentList @(
        '-NoProfile', '-STA', '-EncodedCommand', $encoded
    ) -PassThru
    Wait-Observation 'independent focus-test form' {
        $window = [DesktopInput]::FindWindow($script:other.Id, '', 'YARD focus test')
        if ($window -ne [IntPtr]::Zero) { $window }
    } 4
}

function Post-ActionToast([int]$Count) {
    $xml = Post-Toast 'Post with buttons' message $Count 'New message' 'Reply, or mark it read'
    if (-not $xml.SelectSingleNode('//action[@content="Reply" and @arguments="reply"]') -or
        -not $xml.SelectSingleNode('//action[@content="Mark read" and @arguments="read"]')) {
        throw "GetHistory post-$Count.xml is missing Reply/reply or Mark read/read"
    }
}

function Notification-Case([string]$Name) {
    $tour = if ($Name -eq 'in-front') { 'away' } else { $Name -replace '-(activation|post)$', '' }
    # zlog gives ZED_LOG and the CI default precedence over YARD_LOG.
    $env:YARD_LOG = 'trace'
    $env:ZED_LOG = 'trace'
    Start-Yard $feature.tour $tour
    if (Test-Path -LiteralPath $yardRegistrationPath) {
        Clear-ToastHistory
        [void](Wait-Observation 'empty YARD toast history before the case' { @(Toast-History $yardId).Count -eq 0 })
    }
    switch ($Name) {
        { $_ -in 'simple-post', 'simple-activation' } {
            [void](Post-Toast Post hello 1 Hello 'From the notification tour' -Mouse:($Name -eq 'simple-post'))
            if ($Name -eq 'simple-activation') {
                Activate-Toast Hello 'From the notification tour' yard '' toast
                Check-Response hello ''
            }
        }
        'actions-post' { Post-ActionToast 1 }
        'actions-activation' {
            $count = 0
            foreach ($action in @('Reply', 'Mark read', '')) {
                $count++
                Post-ActionToast $count
                Activate-Toast 'New message' 'Reply, or mark it read' yard $action "toast-$count"
                $id = switch ($action) { 'Reply' { 'reply' } 'Mark read' { 'read' } default { '' } }
                Check-Response message $id
                Clear-ToastHistory
                [void](Wait-Observation 'empty history after activation' { @(Toast-History $yardId).Count -eq 0 })
            }
        }
        'replace' {
            $firstTag = $null
            foreach ($i in 1..3) {
                $xml = Post-Toast 'Post count' counter $i Counter "Count $i" -Mouse
                $tag = $xml.SelectSingleNode('/history/entry').GetAttribute('tag')
                if (-not $tag -or ($firstTag -and $tag -cne $firstTag)) {
                    throw "Expected the tag '$firstTag' to persist across posts, found '$tag' in post-$i.xml"
                }
                $firstTag = $tag
            }
            Capture count-3
        }
        'dismiss' {
            [void](Post-Toast Post dismissable 1 Dismissable 'Dismiss me from the tour')
            Capture before-dismiss
            Click-Yard Dismiss
            Notify-Trace --field tag=dismissable --field kind=dismiss --message dismissed
            try {
                [void](Wait-Observation 'empty YARD toast history after Dismiss' {
                    @(Toast-History $yardId).Count -eq 0
                } 5)
            } finally {
                [void](Toast-Xml after-dismiss @(Toast-History $yardId))
                Capture after-dismiss
            }
        }
        'away' {
            $otherHandle = Start-AwayWindow
            Focus-Window ([IntPtr]$script:yardWindow.Current.NativeWindowHandle)
            Click-Yard 'Post in five seconds'
            Focus-Window $otherHandle
            $foreground = [DesktopInput]::GetForegroundWindow()
            if ($foreground -ne $otherHandle -or $foreground -eq [IntPtr]$script:yardWindow.Current.NativeWindowHandle) {
                throw "Expected focus-test HWND $otherHandle instead of YARD, found $foreground"
            }
            Driver-Log "Focus-test HWND $foreground is foreground and YARD is inactive"
            Trace notification-tour-away --level INFO --message 'posted: no window is in front'
            Notify-Trace --field tag=away --field kind=show --message posted
            [void](Wait-ToastHistory $yardId 'While you were away' 'Posted from the tour' away)
            Assert-ToastRegistration
            Capture away-toast
            Focus-Window ([IntPtr]$script:yardWindow.Current.NativeWindowHandle)
            Read-Card card @('posted')
        }
        'in-front' {
            Click-Yard 'Post in five seconds'
            Trace notification-tour-away --level INFO --message 'not posted: a window is in front'
            if ([DesktopInput]::GetForegroundWindow() -ne [IntPtr]$script:yardWindow.Current.NativeWindowHandle) {
                throw 'YARD was not foreground when the timer completed'
            }
            Read-Card card @('not posted: a window is in front')
            $history = @(Toast-History $yardId)
            [void](Toast-Xml in-front $history)
            if ($history.Count) { throw "Unexpected toast while YARD was foreground ($($history.Count))" }
        }
    }
}


function Run-FeatureCase([string]$Name) {
    $note = if ($Name -notlike '*-activation') { ' Notification delivery check: history only.' } else { '' }
    [void](Run-Case $Name { Notification-Case $Name } -PassNote $note)
}

function Complete-Feature {
    try { Clear-ToastHistory } catch { Write-Warning "Toast history cleanup failed: $_" }
}
