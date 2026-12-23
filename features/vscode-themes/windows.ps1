. (Join-Path $PSScriptRoot '../settings-page/common.ps1')
$themesChecks = Join-Path $PSScriptRoot checks.py

if (-not ('ThemesClientCapture' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Drawing;
using System.Runtime.InteropServices;

public static class ThemesClientCapture {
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

function Invoke-ThemesCheck {
    $ErrorActionPreference = 'Continue'
    $argv = @($args)
    if ($argv.Count -ge 3 -and $argv[0] -eq 'write-settings') {
        $argv[2] = 'base64:' + [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes([string]$argv[2]))
    } elseif ($argv.Count -ge 4 -and $argv[0] -eq 'write-theme') {
        $argv[3] = 'base64:' + [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes([string]$argv[3]))
    }
    $output = & python $themesChecks @argv 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function Capture-ThemesClient([string]$Image) {
    $rect = [ThemesClientCapture]::GetClientScreenRect($script:yardHandle)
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

function Wait-ThemesPixels([string]$Image, [string]$Swatch, [string]$Bg) {
    $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        Capture-ThemesClient $Image
        try {
            Invoke-ThemesCheck pixels (Join-Path $caseDir "$Image.png") windows "$scale" $Swatch $Bg
            return
        } catch {
            $last = $_
            Start-Sleep -Milliseconds 200
        }
    } while ($timer.Elapsed.TotalSeconds -lt 8)
    throw $last
}

function Find-ThemesControl([string]$Label, $ControlType = $null) {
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

function Click-ThemesControl([string]$Label, $ControlType = $null) {
    $includeOffscreen = ($ControlType -ne [System.Windows.Automation.ControlType]::CheckBox)
    $control = Wait-Observation "UIA control '$Label'" {
        Find-SettingsElementOnce $Label $ControlType -IncludeOffscreen:$includeOffscreen
    } 6
    Click-SettingsElement $control $Label $ControlType
    Driver-Log "Clicked UI Automation control '$Label'"
}

function Run-ThemesCase([string]$Name) {
    $homePath = Join-Path $caseDir home
    switch ($Name) {
        themes-plain-shell-text {
            throw [DesktopInputUnavailableException]::new('Theme tour exposes UI-kit Label/Headline/StatusLine text and swatches; no reachable plain GPUI shell text label isolates root text-colour inheritance.')
        }
        themes-derived-accents {
            Invoke-ThemesCheck seed-derived $homePath
            Start-Yard $feature.tour on
            Trace theme-apply --field mode=light --field 'theme=Round22 Light' --message applied
            Read-Card derived-theme @('Registered themes')
            Capture-ThemesClient derived-theme-crop
            Invoke-ThemesCheck derived-pixels (Join-Path $caseDir derived-theme-crop.png)
            Invoke-ThemesCheck derived-logs $homePath
        }
        themes-inactive {
            Start-Yard $feature.tour ''
            Start-Sleep -Milliseconds 400
            Invoke-ThemesCheck logs inactive $homePath
        }
        themes-bundled-and-ext {
            Invoke-ThemesCheck write-settings $homePath '{"theme":{"mode":"dark","dark":"Dark Modern"}}'
            Start-Yard $feature.tour on
            Trace themes-tour-init
            Trace theme-register --field extension=themes_tour
            Trace theme-apply --field mode=dark --field 'theme=Dark Modern' --message applied
            Wait-ThemesPixels dark-modern '#444444' '#1f1f1f'

            Invoke-ThemesCheck write-settings $homePath '{"theme":{"mode":"dark","dark":"Themes Tour VS Code"}}'
            Trace theme-apply --field mode=dark --field 'theme=Themes Tour VS Code' --message applied
            Trace color-snapshot --field 'theme=Themes Tour VS Code'
            Wait-ThemesPixels ext-vscode '#3ba4cb' '#182d3b'

            Invoke-ThemesCheck write-settings $homePath '{"theme":{"mode":"light","light":"Themes Tour Zed"}}'
            Trace theme-apply --field mode=light --field 'theme=Themes Tour Zed' --message applied
            Trace color-snapshot --field 'theme=Themes Tour Zed'
            Wait-ThemesPixels ext-zed '#c06c4a' '#f4ebe7'

            Invoke-ThemesCheck logs no-missing-dark-modern $homePath
        }
        themes-settings-dropdowns {
            Invoke-ThemesCheck write-settings $homePath '{"theme":{"mode":"dark"}}'
            Start-Yard $feature.tour on
            Focus-Window $script:yardHandle
            [System.Windows.Forms.SendKeys]::SendWait('^,')
            Trace settings-editor-open --message opened
            Assert-SettingsPage
            Click-ThemesControl Appearance ([System.Windows.Automation.ControlType]::ListItem)

            Click-ThemesControl Dark ([System.Windows.Automation.ControlType]::ComboBox)
            foreach ($label in @('Dark+', 'Dark Modern', 'Dark High Contrast (High Contrast)', 'One Dark', 'Themes Tour VS Code')) {
                $null = Wait-Observation "Dark dropdown item '$label'" {
                    Find-ThemesControl $label ([System.Windows.Automation.ControlType]::CheckBox)
                } 6
                Driver-Log "UI Automation exposed Dark choice '$label'."
            }
            Capture dark-dropdown $script:yardWindow
            [System.Windows.Forms.SendKeys]::SendWait('{ESC}')
            $null = Wait-Observation 'Dark dropdown closes' {
                $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                -not (Find-YardButton $script:yardWindow 'Themes Tour VS Code' -AnyControlType)
            } 6

            Click-ThemesControl Light ([System.Windows.Automation.ControlType]::ComboBox)
            foreach ($label in @('Light+', 'Light Modern', 'Light High Contrast (High Contrast)', 'One Light', 'Themes Tour Zed')) {
                $null = Wait-Observation "Light dropdown item '$label'" {
                    Find-ThemesControl $label ([System.Windows.Automation.ControlType]::CheckBox)
                } 6
                Driver-Log "UI Automation exposed Light choice '$label'."
            }
            Capture light-dropdown $script:yardWindow
            [System.Windows.Forms.SendKeys]::SendWait('{ESC}')
        }
        themes-live-reload {
            Invoke-ThemesCheck write-settings $homePath '{"theme":{"mode":"dark"}}'
            Start-Yard $feature.tour on
            Trace themes-watch --message started

            $mineV1 = '{"name":"Mine","type":"dark","colors":{"editor.background":"#221133"},"yard.colors":{"themes_tour.swatch":"#e11d48"}}'
            $mineV2 = '{"name":"Mine","type":"dark","colors":{"editor.background":"#113322"},"yard.colors":{"themes_tour.swatch":"#e11d48"}}'
            Invoke-ThemesCheck write-theme $homePath mine.json $mineV1
            Trace themes-reconcile --field added=1 --field changed=0 --field removed=0
            Invoke-ThemesCheck write-settings $homePath '{"theme":{"mode":"dark","dark":"Mine"}}'
            Trace color-snapshot --field theme=Mine
            Wait-ThemesPixels mine-added '#e11d48' '#221133'

            Invoke-ThemesCheck write-theme $homePath mine.json $mineV2
            Trace themes-reconcile --field added=0 --field changed=1 --field removed=0
            Trace color-snapshot --field theme=Mine --minimum 2
            Wait-ThemesPixels mine-edited '#e11d48' '#113322'

            Invoke-ThemesCheck remove-theme $homePath mine.json
            Trace themes-reconcile --field removed=1
            Trace color-snapshot --field 'theme=One Dark' --minimum 2
            Wait-ThemesPixels mine-removed '#444444' '#3b414d'

            Invoke-ThemesCheck write-theme $homePath mine.json $mineV2
            Trace themes-reconcile --field added=1 --minimum 2
            Trace color-snapshot --field theme=Mine --minimum 3
            Wait-ThemesPixels mine-restored '#e11d48' '#113322'
            Invoke-ThemesCheck logs missing-mine $homePath
        }
    }
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-ThemesCase $Name })
}
