$a11yPrefsChecks = Join-Path $PSScriptRoot checks.py

if (-not ('A11yPrefsNative' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Drawing;
using System.Runtime.InteropServices;

public static class A11yPrefsNative {
    [StructLayout(LayoutKind.Sequential)]
    struct RECT { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)]
    struct POINT { public int X, Y; }
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    public struct HIGHCONTRASTW {
        public uint cbSize;
        public uint dwFlags;
        public IntPtr lpszDefaultScheme;
    }

    const uint SPI_GETHIGHCONTRAST = 0x0042;
    const uint SPI_SETHIGHCONTRAST = 0x0043;
    const uint HCF_HIGHCONTRASTON = 0x00000001;
    const uint SPIF_UPDATEINIFILE = 0x01;
    const uint SPIF_SENDCHANGE = 0x02;

    [DllImport("user32.dll", SetLastError = true)]
    static extern bool GetClientRect(IntPtr hWnd, out RECT rect);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool ClientToScreen(IntPtr hWnd, ref POINT point);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool SystemParametersInfoW(uint action, uint param, ref HIGHCONTRASTW hc, uint winIni);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern IntPtr SendMessageTimeoutW(IntPtr hWnd, uint msg, UIntPtr wParam,
        string lParam, uint flags, uint timeout, out UIntPtr result);

    public static Rectangle GetClientScreenRect(IntPtr hwnd) {
        RECT r;
        if (!GetClientRect(hwnd, out r)) throw new System.ComponentModel.Win32Exception();
        POINT pt = new POINT { X = 0, Y = 0 };
        if (!ClientToScreen(hwnd, ref pt)) throw new System.ComponentModel.Win32Exception();
        return new Rectangle(pt.X, pt.Y, r.Right - r.Left, r.Bottom - r.Top);
    }

    public static bool GetHighContrast() {
        var hc = new HIGHCONTRASTW { cbSize = (uint)Marshal.SizeOf(typeof(HIGHCONTRASTW)) };
        if (!SystemParametersInfoW(SPI_GETHIGHCONTRAST, hc.cbSize, ref hc, 0))
            throw new System.ComponentModel.Win32Exception();
        return (hc.dwFlags & HCF_HIGHCONTRASTON) != 0;
    }

    public static bool TrySetHighContrast(bool enabled) {
        var hc = new HIGHCONTRASTW { cbSize = (uint)Marshal.SizeOf(typeof(HIGHCONTRASTW)) };
        if (!SystemParametersInfoW(SPI_GETHIGHCONTRAST, hc.cbSize, ref hc, 0)) return false;
        if (enabled) hc.dwFlags |= HCF_HIGHCONTRASTON;
        else hc.dwFlags &= ~HCF_HIGHCONTRASTON;
        return SystemParametersInfoW(SPI_SETHIGHCONTRAST, hc.cbSize, ref hc, SPIF_UPDATEINIFILE | SPIF_SENDCHANGE);
    }

    public static void BroadcastSettingChange(string area) {
        UIntPtr res;
        SendMessageTimeoutW((IntPtr)0xffff, 0x001A, UIntPtr.Zero, area, 0x0002, 2000, out res);
    }
}
'@ -ReferencedAssemblies System.Drawing
}

function Invoke-A11yPrefsCheck {
    $ErrorActionPreference = 'Continue'
    $argv = @($args)
    if ($argv.Count -ge 3 -and $argv[0] -in @('write-settings', 'check-settings')) {
        $argv[2] = 'base64:' + [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes([string]$argv[2]))
    }
    $output = & python $a11yPrefsChecks @argv 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function Capture-A11yClient([string]$Image) {
    $rect = [A11yPrefsNative]::GetClientScreenRect($script:yardHandle)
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

function Capture-A11yRect([string]$Image, $Bounds) {
    $screen = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $rect = [Drawing.Rectangle]::FromLTRB([int]$Bounds.Left, [int]$Bounds.Top, [int]$Bounds.Right, [int]$Bounds.Bottom)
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

function Wait-A11yPanelOcr([string]$Image, [string[]]$Patterns) {
    $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
    $region = [Drawing.Rectangle]::new(0, 0, [int](640 * $scale), [int](520 * $scale))
    $panelImage = "$Image-panel"
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        Capture $panelImage $script:yardWindow $region
        try {
            Invoke-A11yPrefsCheck panel-ocr $tesseract (Join-Path $caseDir "$panelImage.png") @Patterns
            return
        } catch {
            $last = $_
            Start-Sleep -Milliseconds 200
        }
    } while ($timer.Elapsed.TotalSeconds -lt 8)
    throw $last
}

function Wait-A11yPanelColor([string]$Image, [string]$Hex) {
    $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        Capture-A11yClient $Image
        try {
            Invoke-A11yPrefsCheck panel-color (Join-Path $caseDir "$Image.png") windows "$scale" $Hex 14
            return
        } catch {
            $last = $_
            Start-Sleep -Milliseconds 200
        }
    } while ($timer.Elapsed.TotalSeconds -lt 6)
    throw $last
}

function Close-A11yPrefsClean {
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

function Run-A11yPrefsCase([string]$Name) {
    $homePath = Join-Path $caseDir home
    switch ($Name) {
        a11y-prefs-inactive {
            Start-Yard $feature.tour ''
            Start-Sleep -Milliseconds 400
            $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
            if (Find-YardButton $script:yardWindow 'Show toast' -AnyControlType) {
                throw 'Inactive a11y_prefs_tour exposed Show toast.'
            }
            Invoke-A11yPrefsCheck trace inactive $homePath
        }
        a11y-prefs-high-contrast {
            $sDark = '{"theme":{"mode":"dark"}}'
            $sHcDark = '{"theme":{"mode":"dark"},"accessibility":{"high_contrast":"on"}}'
            $sHcLight = '{"theme":{"mode":"light"},"accessibility":{"high_contrast":"on"}}'
            Invoke-A11yPrefsCheck write-settings $homePath $sDark
            Start-Yard $feature.tour on
            Trace a11y-prefs-tour-init
            Trace a11y-preferences --field source=windows
            Wait-A11yPanelOcr one-dark @('theme\W+one dark', 'high contrast\W+off')
            Wait-A11yPanelColor one-dark '#2f343e'

            Invoke-A11yPrefsCheck write-settings $homePath $sHcDark
            Trace a11y-apply --field high_contrast=True
            Trace color-snapshot --field 'theme=Dark High Contrast'
            Wait-A11yPanelOcr hc-dark @('theme\W+dark high contrast', 'high contrast\W+on')
            Wait-A11yPanelColor hc-dark '#000000'
            Invoke-A11yPrefsCheck check-settings $homePath $sHcDark

            Invoke-A11yPrefsCheck write-settings $homePath $sHcLight
            Trace color-snapshot --field 'theme=Light High Contrast'
            Wait-A11yPanelOcr hc-light @('theme\W+light high contrast', 'high contrast\W+on')
            Wait-A11yPanelColor hc-light '#ffffff'
            Invoke-A11yPrefsCheck check-settings $homePath $sHcLight

            Invoke-A11yPrefsCheck write-settings $homePath $sDark
            Trace a11y-apply --field high_contrast=False --minimum 2
            Trace color-snapshot --field 'theme=One Dark' --minimum 2
            Wait-A11yPanelOcr restored @('theme\W+one dark', 'high contrast\W+off')
            Wait-A11yPanelColor restored '#2f343e'
        }
        a11y-prefs-system-hc {
            $origHc = [A11yPrefsNative]::GetHighContrast()
            try {
                $ok = [A11yPrefsNative]::TrySetHighContrast($true)
                Start-Sleep -Milliseconds 400
                $observed = [A11yPrefsNative]::GetHighContrast()
                [void][A11yPrefsNative]::TrySetHighContrast($false)
                Start-Sleep -Milliseconds 400
                if (-not $ok -or -not $observed) {
                    throw [DesktopInputUnavailableException]::new("Runner did not enable Windows high contrast via SPI_SETHIGHCONTRAST (returned=$ok, SPI_GETHIGHCONTRAST=$observed).")
                }

                Invoke-A11yPrefsCheck write-settings $homePath '{"theme":{"mode":"dark"},"accessibility":{"high_contrast":"system"}}'
                Start-Yard $feature.tour on
                Trace a11y-preferences --field source=windows
                Wait-A11yPanelOcr sys-off @('theme\W+one dark', 'high contrast\W+off')
                Wait-A11yPanelColor sys-off '#2f343e'

                [void][A11yPrefsNative]::TrySetHighContrast($true)
                Trace a11y-apply --field high_contrast=True
                Trace color-snapshot --field 'theme=Dark High Contrast'
                Wait-A11yPanelOcr sys-on @('theme\W+dark high contrast', 'high contrast\W+on')
                Wait-A11yPanelColor sys-on '#000000'

                [void][A11yPrefsNative]::TrySetHighContrast($false)
                Trace a11y-apply --field high_contrast=False --minimum 2
                Trace color-snapshot --field 'theme=One Dark' --minimum 2
                Wait-A11yPanelOcr sys-restored @('theme\W+one dark', 'high contrast\W+off')
                Wait-A11yPanelColor sys-restored '#2f343e'
            } finally {
                try { [void][A11yPrefsNative]::TrySetHighContrast($origHc) } catch {}
            }
        }
        a11y-prefs-reduce-motion {
            $sOn = '{"theme":{"mode":"dark"},"accessibility":{"reduce_motion":"on"}}'
            $sOff = '{"theme":{"mode":"dark"},"accessibility":{"reduce_motion":"off"}}'
            Invoke-A11yPrefsCheck write-settings $homePath $sOn
            Start-Yard $feature.tour on
            Trace a11y-apply --field high_contrast=False --field reduce_motion=True --field text_scale=1.0
            Wait-A11yPanelOcr rm-on @('reduced motion\W+on')

            $inputEl = Wait-Observation 'TextInput in accessibility preferences tour' {
                $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                Find-Element $script:yardWindow @{ ControlType = $editType; IsOffscreen = $false }
            } 6
            Focus-Window $script:yardHandle
            Click-Element $inputEl
            Start-Sleep -Milliseconds 350
            $bounds = $inputEl.Current.BoundingRectangle
            Capture-A11yRect 'caret-rm-1' $bounds
            Start-Sleep -Milliseconds 550
            Capture-A11yRect 'caret-rm-2' $bounds
            Start-Sleep -Milliseconds 550
            Capture-A11yRect 'caret-rm-3' $bounds
            Invoke-A11yPrefsCheck caret steady (Join-Path $caseDir 'caret-rm-1.png') (Join-Path $caseDir 'caret-rm-2.png') (Join-Path $caseDir 'caret-rm-3.png')

            Click-Yard 'Show toast'
            Trace toast-show --field kind=info
            $null = Wait-Observation 'a11y tour toast in UIA' {
                $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                Find-YardButton $script:yardWindow 'Accessibility preferences tour' -AnyControlType
            } 6
            Capture toast-rm-on $script:yardWindow

            Invoke-A11yPrefsCheck write-settings $homePath $sOff
            Trace a11y-apply --field reduce_motion=False
            Wait-A11yPanelOcr rm-off @('reduced motion\W+off')
            Focus-Window $script:yardHandle
            Click-Element $inputEl
            Start-Sleep -Milliseconds 250
            $frames = @()
            for ($idx = 1; $idx -le 8; $idx++) {
                Capture-A11yRect "caret-blink-$idx" $bounds
                $frames += (Join-Path $caseDir "caret-blink-$idx.png")
                Start-Sleep -Milliseconds 220
            }
            Invoke-A11yPrefsCheck caret blinking @frames
        }
        a11y-prefs-text-scale {
            [Windows.UI.ViewManagement.UISettings, Windows.UI.ViewManagement, ContentType=WindowsRuntime] | Out-Null
            $regPath = 'HKCU:\Software\Microsoft\Accessibility'
            $hadKey = Test-Path $regPath
            $origVal = if ($hadKey) { (Get-ItemProperty -LiteralPath $regPath -Name TextScaleFactor -ErrorAction SilentlyContinue).TextScaleFactor } else { $null }
            try {
                if (-not $hadKey) { [void](New-Item -Path $regPath -Force) }
                [void](New-ItemProperty -LiteralPath $regPath -Name TextScaleFactor -Value 150 -PropertyType DWord -Force)
                [A11yPrefsNative]::BroadcastSettingChange('Accessibility')
                Start-Sleep -Milliseconds 300
                $uiSettings = [Windows.UI.ViewManagement.UISettings]::new()
                $detected = [double]$uiSettings.TextScaleFactor
                Driver-Log "WinRT UISettings.TextScaleFactor after setting registry to 150: $detected"
                if ([Math]::Abs($detected - 1.5) -gt 0.05) {
                    throw [DesktopInputUnavailableException]::new("Runner UISettings.TextScaleFactor remained $detected after writing HKCU Accessibility TextScaleFactor=150.")
                }

                $sScaled = '{"theme":{"mode":"dark","ui_font_size":14}}'
                $sOff = '{"theme":{"mode":"dark","ui_font_size":14},"accessibility":{"text_scale":"off"}}'
                Invoke-A11yPrefsCheck write-settings $homePath $sScaled
                Start-Yard $feature.tour on
                Trace a11y-apply --field text_scale=1.5
                Wait-A11yPanelOcr scale-150 @('text scale\W+150%')
                $btnScaled = Wait-Observation 'Show toast button at 150%' {
                    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                    Find-YardButton $script:yardWindow 'Show toast'
                } 6
                $h150 = $btnScaled.Current.BoundingRectangle.Height
                Invoke-A11yPrefsCheck check-settings $homePath $sScaled

                Invoke-A11yPrefsCheck write-settings $homePath $sOff
                Trace a11y-apply --field text_scale=1.0
                Wait-A11yPanelOcr scale-off @('text scale\W+100%')
                $btnOff = Wait-Observation 'Show toast button at 100%' {
                    $script:yardWindow = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                    Find-YardButton $script:yardWindow 'Show toast'
                } 6
                $h100 = $btnOff.Current.BoundingRectangle.Height
                Driver-Log "Show toast button height: 150%=$h150 px, off=$h100 px"
                if ($h150 -le $h100 * 1.15) {
                    throw "Expected button height at 150% ($h150) to grow over 100% ($h100)."
                }
                Invoke-A11yPrefsCheck check-settings $homePath $sOff
            } finally {
                try {
                    if ($null -eq $origVal) { Remove-ItemProperty -LiteralPath $regPath -Name TextScaleFactor -ErrorAction SilentlyContinue }
                    else { [void](New-ItemProperty -LiteralPath $regPath -Name TextScaleFactor -Value $origVal -PropertyType DWord -Force) }
                    [A11yPrefsNative]::BroadcastSettingChange('Accessibility')
                } catch {}
            }
        }
    }
    Close-A11yPrefsClean
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-A11yPrefsCase $Name })
}
