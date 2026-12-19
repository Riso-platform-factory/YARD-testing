$colorsChecks = Join-Path $PSScriptRoot checks.py

if (-not ('ColorsClientCapture' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Drawing;
using System.Runtime.InteropServices;

public static class ColorsClientCapture {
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

function Invoke-ColorsCheck {
    $ErrorActionPreference = 'Continue'
    $argv = @($args)
    if ($argv.Count -ge 3 -and $argv[0] -eq 'write-settings') {
        $argv[2] = 'base64:' + [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes([string]$argv[2]))
    }
    $output = & python $colorsChecks @argv 2>&1
    if ($LASTEXITCODE -ne 0) { throw ($output -join ' ') }
    Driver-Log ($output -join ' ')
}

function Capture-ColorsClient([string]$Image) {
    $rect = [ColorsClientCapture]::GetClientScreenRect($script:yardHandle)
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

function Wait-ColorsSwatches([string]$Image, [string]$Accent, [string]$Badge, [string]$Focused) {
    $scale = [DesktopInput]::GetDpiForWindow($script:yardHandle) / 96.0
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        Capture-ColorsClient $Image
        try {
            Invoke-ColorsCheck swatches (Join-Path $caseDir "$Image.png") windows "$scale" $Accent $Badge $Focused
            return
        } catch {
            $last = $_
            Start-Sleep -Milliseconds 200
        }
    } while ($timer.Elapsed.TotalSeconds -lt 6)
    throw $last
}

function Close-ColorsClean {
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

function Run-ColorsCase([string]$Name) {
    $homePath = Join-Path $caseDir home
    switch ($Name) {
        colors-inactive {
            Start-Yard $feature.tour ''
            Start-Sleep -Milliseconds 400
            Invoke-ColorsCheck logs inactive $homePath
        }
        colors-defaults {
            Invoke-ColorsCheck write-settings $homePath '{"theme":{"mode":"dark"}}'
            Start-Yard $feature.tour on
            Trace colors-tour-init
            Trace color-register --field extension=colors_tour --field count=2
            Trace color-snapshot --field 'theme=One Dark'
            Wait-ColorsSwatches defaults '#47679e' '#1e3a8a' '#47679e'
        }
        colors-overrides {
            Invoke-ColorsCheck write-settings $homePath '{"theme":{"mode":"dark"}}'
            Start-Yard $feature.tour on
            Trace color-register --field extension=colors_tour --field count=2
            Wait-ColorsSwatches initial '#47679e' '#1e3a8a' '#47679e'

            Invoke-ColorsCheck write-settings $homePath '{"theme":{"mode":"dark","color_customizations":{"border_focused":"#f97316"}}}'
            Trace color-snapshot --field 'theme=One Dark' --minimum 2
            Wait-ColorsSwatches orange '#f97316' '#1e3a8a' '#f97316'

            Invoke-ColorsCheck write-settings $homePath '{"theme":{"mode":"dark","color_customizations":{"border_focused":"#f97316","[One Dark]":{"colors_tour.badge":"#16a34a"}}}}'
            Trace color-snapshot --field 'theme=One Dark' --minimum 3
            Wait-ColorsSwatches scoped '#f97316' '#16a34a' '#f97316'

            Invoke-ColorsCheck write-settings $homePath '{"theme":{"mode":"dark"}}'
            Trace color-snapshot --field 'theme=One Dark' --minimum 4
            Wait-ColorsSwatches reset '#47679e' '#1e3a8a' '#47679e'
            Invoke-ColorsCheck logs no-values $homePath
        }
        colors-invalid-and-light {
            $darkCfg = '{"theme":{"mode":"dark","color_customizations":{"border_focused":"#f97316","[One Dark]":{"colors_tour.badge":"#16a34a"},"background":"not-a-color","colors_tour.missing":"#000"}}}'
            $lightCfg = '{"theme":{"mode":"light","color_customizations":{"border_focused":"#f97316","[One Dark]":{"colors_tour.badge":"#16a34a"},"background":"not-a-color","colors_tour.missing":"#000"}}}'
            Invoke-ColorsCheck write-settings $homePath $darkCfg
            Start-Yard $feature.tour on
            Trace color-snapshot --field 'theme=One Dark'
            Wait-ColorsSwatches dark-with-invalid '#f97316' '#16a34a' '#f97316'

            Invoke-ColorsCheck write-settings $homePath $lightCfg
            Trace color-snapshot --field 'theme=One Light'
            Wait-ColorsSwatches light '#2563eb' '#dbeafe' '#f97316'
            Invoke-ColorsCheck logs warnings $homePath
        }
    }
    Close-ColorsClean
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name { Run-ColorsCase $Name })
}
