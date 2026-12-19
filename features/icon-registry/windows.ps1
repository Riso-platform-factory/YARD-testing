. (Join-Path $PSScriptRoot '../settings-page/common.ps1')
$iconsChecks = Join-Path $PSScriptRoot checks.py

if (-not ('IconsClientCapture' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Drawing;
using System.Runtime.InteropServices;

public static class IconsClientCapture {
    [StructLayout(LayoutKind.Sequential)]
    struct RECT { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)]
    struct POINT { public int X, Y; }

    [DllImport("user32.dll", SetLastError = true)]
    static extern bool GetClientRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool ClientToScreen(IntPtr hWnd, ref POINT point);

    public static Rectangle GetClientScreenRect(IntPtr hwnd) {
        RECT r;
        if (!GetClientRect(hwnd, out r)) throw new System.ComponentModel.Win32Exception();
        POINT pt = new POINT { X = 0, Y = 0 };
        if (!ClientToScreen(hwnd, ref pt)) throw new System.ComponentModel.Win32Exception();
        return new Rectangle(pt.X, pt.Y, r.Right - r.Left, r.Bottom - r.Top);
    }
}
'@ -ReferencedAssemblies System.Drawing
}

function Invoke-IconsCheck {
    $ErrorActionPreference = 'Continue'
    $argv = @($args)
    if ($argv.Count -ge 3 -and $argv[0] -eq 'write-settings') {
        $argv[2] = 'base64:' + [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes([string]$argv[2]))
    }
    $output = & python $iconsChecks @argv 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function Capture-IconsClient([string]$Image) {
    $rect = [IconsClientCapture]::GetClientScreenRect($script:yardHandle)
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $crop = [Drawing.Rectangle]::Intersect($screen, $rect)
    if ($crop.Width -le 0 -or $crop.Height -le 0) { throw "Empty client rect for $Image" }
    $bitmap = [Drawing.Bitmap]::new($crop.Width, $crop.Height)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.CopyFromScreen($crop.Location, [Drawing.Point]::Empty, $crop.Size)
        $bitmap.Save((Join-Path $caseDir "$Image.png"), [Drawing.Imaging.ImageFormat]::Png)
    } finally {
        $graphics.Dispose()
        $bitmap.Dispose()
    }
}

function Capture-IconsControl([string]$Label, [string]$Image) {
    $control = Wait-Observation "UIA control '$Label'" {
        $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
        Find-YardButton $script:yardWindow $Label -AnyControlType
    } 6
    $b = $control.Current.BoundingRectangle
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $rect = [Drawing.Rectangle]::FromLTRB([int]$b.Left, [int]$b.Top, [int]$b.Right, [int]$b.Bottom)
    $crop = [Drawing.Rectangle]::Intersect($screen, $rect)
    $bitmap = [Drawing.Bitmap]::new($crop.Width, $crop.Height)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    try {
        $graphics.CopyFromScreen($crop.Location, [Drawing.Point]::Empty, $crop.Size)
        $bitmap.Save((Join-Path $caseDir "$Image.png"), [Drawing.Imaging.ImageFormat]::Png)
    } finally {
        $graphics.Dispose()
        $bitmap.Dispose()
    }
}

function Find-IconsControl([string]$Label, $ControlType = $null) {
    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
    if ($ControlType) {
        $found = Find-Element $script:yardWindow @{ Name = $Label; ControlType = $ControlType; IsOffscreen = $false }
        if ($found) { return $found }
        Get-RawUiaDescendants $script:yardWindow | Where-Object {
            $_.Current.Name -ceq $Label -and $_.Current.ControlType -eq $ControlType -and -not $_.Current.IsOffscreen
        } | Select-Object -First 1
    } else {
        Find-YardButton $script:yardWindow $Label -AnyControlType
    }
}

function Click-IconsControl([string]$Label, $ControlType = $null) {
    $includeOffscreen = ($ControlType -ne [System.Windows.Automation.ControlType]::CheckBox)
    $control = Wait-Observation "UIA control '$Label'" {
        Find-SettingsElementOnce $Label $ControlType -IncludeOffscreen:$includeOffscreen
    } 6
    Click-SettingsElement $control $Label $ControlType
    Driver-Log "Clicked UI Automation control '$Label'"
}

function Close-IconsClean {
    if (-not $script:app) { return }
    if (-not $script:app.CloseMainWindow()) { throw 'Could not close YARD window cleanly.' }
    if (-not $script:app.WaitForExit(15000) -or $script:app.ExitCode -ne 0) {
        throw "YARD did not exit cleanly (HasExited=$($script:app.HasExited))."
    }
    $script:app.Dispose()
    $script:app = $null
    $script:yardWindow = $null
    $script:yardHandle = [IntPtr]::Zero
}

function Run-IconsCase([string]$Name) {
    $homePath = Join-Path $caseDir home
    switch ($Name) {
        icons-inactive {
            Start-Yard $feature.tour ''
            Start-Sleep -Milliseconds 400
            Invoke-IconsCheck logs inactive $homePath
        }
        icons-theme-tint {
            Invoke-IconsCheck write-settings $homePath '{"theme":{"mode":"dark"}}'
            Start-Yard $feature.tour on
            Trace icons-tour-init
            Trace icon-register --field extension=icons_tour --field name=beacon --message 'registered icon'
            Trace icon-register --field extension=icons_tour --field name=orbit --message 'registered icon'
            Trace product-icon-theme-register --field extension=icons_tour --field 'theme=Tour Outline'
            Trace product-icon-themes-finish
            Start-Sleep -Milliseconds 300
            Capture-IconsClient dark

            Invoke-IconsCheck write-settings $homePath '{"theme":{"mode":"light"}}'
            Trace theme-apply --field mode=light --field 'theme=One Light' --message applied
            Start-Sleep -Milliseconds 300
            Capture-IconsClient light
            $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
            Invoke-IconsCheck theme-tint (Join-Path $caseDir 'dark.png') (Join-Path $caseDir 'light.png') windows "$scale"
        }
        icons-product-theme {
            Invoke-IconsCheck write-settings $homePath '{"theme":{"mode":"dark"}}'
            Start-Yard $feature.tour on
            Trace icons-tour-init
            Start-Sleep -Milliseconds 300
            Capture-IconsClient before
            Capture-IconsControl 'Show toast' btn-before
            Capture-IconsControl 'Close Beacon' tab-close-before

            Invoke-IconsCheck write-settings $homePath '{"theme":{"mode":"dark","product_icon_theme":"Tour Outline"}}'
            Trace product-icon-theme-apply --field 'theme=Tour Outline' --message 'applied product icon theme'
            Start-Sleep -Milliseconds 300
            Capture-IconsClient outline
            Capture-IconsControl 'Show toast' btn-outline
            Capture-IconsControl 'Close Beacon' tab-close-outline

            Click-Yard 'Show toast'
            Trace toast-show --field kind=info
            $null = Wait-Observation 'icons tour toast in UIA' {
                $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                Find-YardButton $script:yardWindow 'Product icons are active' -AnyControlType
            } 6
            $null = Wait-Observation 'Dismiss button on toast' {
                $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                Find-YardButton $script:yardWindow 'Dismiss'
            } 6
            Capture toast-outline $script:yardWindow
            Click-Yard 'Dismiss'

            Invoke-IconsCheck write-settings $homePath '{"theme":{"mode":"dark","product_icon_theme":"Default"}}'
            Trace product-icon-theme-apply --field theme=Default --message 'applied product icon theme'
            Start-Sleep -Milliseconds 300
            Capture-IconsClient restored
            Capture-IconsControl 'Show toast' btn-restored
            Capture-IconsControl 'Close Beacon' tab-close-restored

            $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
            Invoke-IconsCheck product-theme (Join-Path $caseDir 'before.png') (Join-Path $caseDir 'outline.png') (Join-Path $caseDir 'restored.png') windows "$scale"
            Invoke-IconsCheck crop-diff (Join-Path $caseDir 'btn-before.png') (Join-Path $caseDir 'btn-outline.png') (Join-Path $caseDir 'btn-restored.png') 'Show toast button'
            Invoke-IconsCheck crop-diff (Join-Path $caseDir 'tab-close-before.png') (Join-Path $caseDir 'tab-close-outline.png') (Join-Path $caseDir 'tab-close-restored.png') 'Close Beacon tab button'
        }
        icons-unknown-theme {
            Invoke-IconsCheck write-settings $homePath '{"theme":{"mode":"dark","product_icon_theme":"Nothing"}}'
            Start-Yard $feature.tour on
            Trace product-icon-theme-apply --field theme=Nothing --message 'applied product icon theme'
            Start-Sleep -Milliseconds 300
            Capture-IconsClient unknown
            $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
            Invoke-IconsCheck verify-default-dark (Join-Path $caseDir 'unknown.png') windows "$scale"
            Invoke-IconsCheck logs unknown-theme $homePath
        }
        icons-settings-editor {
            Invoke-IconsCheck write-settings $homePath '{"theme":{"mode":"dark"}}'
            Start-Yard $feature.tour on
            Focus-Window $script:yardHandle
            [System.Windows.Forms.SendKeys]::SendWait('^,')
            Trace settings-editor-open --message opened
            Assert-SettingsPage
            Click-IconsControl Appearance ([System.Windows.Automation.ControlType]::ListItem)
            Click-IconsControl 'Product icon theme' ([System.Windows.Automation.ControlType]::ComboBox)
            foreach ($label in @('Default', 'Tour Outline')) {
                $null = Wait-Observation "Product icon theme choice '$label'" {
                    Find-IconsControl $label ([System.Windows.Automation.ControlType]::CheckBox)
                } 6
                Driver-Log "UI Automation exposed Product icon theme choice '$label'."
            }
            Capture product-icon-dropdown $script:yardWindow
            [System.Windows.Forms.SendKeys]::SendWait('{ESC}')
        }
    }
    Close-IconsClean
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-IconsCase $Name })
}
