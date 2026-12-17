. (Join-Path $PSScriptRoot '../settings-page/common.ps1')
if (-not ('ManagedNativeUia' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

// accesskit_windows 0.34.0 maps Node::description to UIA_FullDescriptionPropertyId (30159)
// and Node::placeholder to UIA_HelpTextPropertyId. PowerShell 5.1 managed UIA predates
// FullDescription, so read it through the system native UIA COM client.
// Source: https://docs.rs/crate/accesskit_windows/0.34.0/source/src/node.rs
// property getter mappings: FullDescription -> description, HelpText -> placeholder.
public static class ManagedNativeUia {
    // Use the same raw child path as the managed snapshot, never a name-only lookup.
    public static string GetDescription(IntPtr hwnd, int[] path, string name, int controlType) {
        var clsid = new Guid("ff48dba4-60ef-4201-aa87-54103eef594e");
        var client = (IAutomation)Activator.CreateInstance(Type.GetTypeFromCLSID(clsid));
        var element = client.ElementFromHandle(hwnd);
        var walker = client.GetRawViewWalker();
        foreach (int index in path) {
            element = walker.GetFirstChildElement(element);
            for (int i = 0; i < index && element != null; i++)
                element = walker.GetNextSiblingElement(element);
            if (element == null) throw new InvalidOperationException("UIA tree changed during observation");
        }
        if ((element.GetCurrentPropertyValue(30005) as string ?? "") != name ||
            Convert.ToInt32(element.GetCurrentPropertyValue(30003)) != controlType)
            throw new InvalidOperationException("UIA tree changed during observation");
        return element.GetCurrentPropertyValue(30159) as string ?? "";
    }

    [ComImport, Guid("30cbe57d-d9d0-452a-ab13-7ac5ac4825ee"),
     InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IAutomation {
        void CompareElements();
        void CompareRuntimeIds();
        void GetRootElement();
        IElement ElementFromHandle(IntPtr hwnd);
        void ElementFromPoint();
        void GetFocusedElement();
        void GetRootElementBuildCache();
        void ElementFromHandleBuildCache();
        void ElementFromPointBuildCache();
        void GetFocusedElementBuildCache();
        void CreateTreeWalker();
        void GetControlViewWalker();
        void GetContentViewWalker();
        IWalker GetRawViewWalker();
        void GetRawViewCondition();
        void GetControlViewCondition();
        void GetContentViewCondition();
        void CreateCacheRequest();
        void CreateTrueCondition();
        void CreateFalseCondition();
        ICondition CreatePropertyCondition(int id, [MarshalAs(UnmanagedType.Struct)] object value);
    }

    [ComImport, Guid("d22108aa-8ac5-49a5-837b-37bbb3d7591e"),
     InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IElement {
        void SetFocus();
        void GetRuntimeId();
        IElement FindFirst(int scope, ICondition condition);
        void FindAll();
        void FindFirstBuildCache();
        void FindAllBuildCache();
        void BuildUpdatedCache();
        [return: MarshalAs(UnmanagedType.Struct)]
        object GetCurrentPropertyValue(int id);
    }

    [ComImport, Guid("4042c624-389c-4afc-a630-9df854a541fc"),
     InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IWalker {
        void GetParentElement();
        IElement GetFirstChildElement(IElement element);
        void GetLastChildElement();
        IElement GetNextSiblingElement(IElement element);
    }

    [ComImport, Guid("352ffba8-0973-437c-a61f-f64cafd81df9"),
     InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ICondition {}
}
'@
}

function Read-ManagedNode($Node, [int[]]$Path = @()) {
    $value = ''
    $editable = $false
    $pattern = $null
    if ($Node.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$pattern)) {
        $value = $pattern.Current.Value
        $editable = -not $pattern.Current.IsReadOnly
    }
    $action = $false
    foreach ($kind in @([System.Windows.Automation.InvokePattern]::Pattern,
                        [System.Windows.Automation.TogglePattern]::Pattern,
                        [System.Windows.Automation.ExpandCollapsePattern]::Pattern,
                        [System.Windows.Automation.RangeValuePattern]::Pattern)) {
        $pattern = $null
        if ($Node.TryGetCurrentPattern($kind, [ref]$pattern)) { $action = $true }
    }
    $children = @()
    $walker = [System.Windows.Automation.TreeWalker]::RawViewWalker
    $child = $walker.GetFirstChild($Node)
    $index = 0
    while ($child) {
        $children += Read-ManagedNode $child ($Path + @($index))
        $index++
        $child = $walker.GetNextSibling($child)
    }
    return @{ name = $Node.Current.Name; description = [ManagedNativeUia]::GetDescription($script:yardHandle, $Path, $Node.Current.Name, $Node.Current.ControlType.Id); value = $value
              role = $Node.Current.ControlType.ProgrammaticName; editable = $editable
              enabled = $Node.Current.IsEnabled; action = $action; children = @($children) }
}

function Run-FeatureCase([string]$Name) {
    [void](Run-Case $Name {
        $managedCase = $Name -replace '^managed-config-', ''
        $policy = Join-Path $source "examples/managed_config_tour/policies/$managedCase.json"
        $env:YARD_POLICY_FILE = $policy
        $helper = Join-Path $PSScriptRoot 'checks.py'
        function Observe-Managed([string]$View) {
            [void](Wait-Observation "managed-config accessibility $View" {
                $root = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                $file = Join-Path $caseDir "$View.json"
                Read-ManagedNode $root | ConvertTo-Json -Depth 100 | Set-Content -Encoding UTF8 $file
                & python $helper tree $managedCase $policy $file --view $View
                if ($LASTEXITCODE -eq 0) { return $true }
            })
        }
        try {
            Start-Yard $feature.tour $managedCase
            Trace managed-config-tour-init
            Observe-Managed card
            if ($managedCase -in @('locked', 'updates')) {
                if ($managedCase -eq 'locked') { Click-Yard 'Open settings' }
                else {
                    Focus-Window $script:yardHandle
                    [Windows.Forms.SendKeys]::SendWait('^,')
                }
                Trace settings-editor-open
                Assert-SettingsPage
                $sections = if ($managedCase -eq 'locked') { @('Appearance', 'Network') } else { @('General') }
                foreach ($section in $sections) {
                    [void](Wait-Observation "select settings section $section" {
                        # Refresh the main-window accessibility root after page navigation.
                        # Click-Yard refreshes it for locked; do so on every retry here.
                        $root = [System.Windows.Automation.AutomationElement]::FromHandle($script:yardHandle)
                        $items = @(Get-RawUiaDescendants $root | Where-Object {
                            $_.Current.Name -ceq $section -and $_.Current.ControlType -eq [System.Windows.Automation.ControlType]::ListItem
                        })
                        if ($items.Count -ne 1) { return $false }
                        $item = $items[0]
                        $scroll = Get-Pattern $item ([System.Windows.Automation.ScrollItemPattern]::Pattern)
                        if ($scroll) { $scroll.ScrollIntoView() }
                        $selection = Get-Pattern $item ([System.Windows.Automation.SelectionItemPattern]::Pattern)
                        if ($selection) { $selection.Select() }
                        else {
                            $invoke = Get-Pattern $item ([System.Windows.Automation.InvokePattern]::Pattern)
                            if ($invoke) { $invoke.Invoke() }
                            elseif (-not $item.Current.IsOffscreen -and -not $item.Current.BoundingRectangle.IsEmpty) {
                                Click-Element $item
                            } else { return $false }
                        }
                        return $true
                    })
                    # Finding/invoking an option is not evidence that its content rendered.
                    Observe-Managed $section
                }
                [Windows.Forms.SendKeys]::SendWait('^w')
                if ($managedCase -eq 'locked') {
                    Click-Yard 'Change theme mode'
                    Trace managed-config-tour-change --message "change refused" --level INFO --event-field reason=managed
                    Observe-Managed refusal
                }
            }
            Capture final
            Stop-TestProcess $script:app
            $script:app = $null
            & python $helper logs $managedCase $policy (Join-Path $caseDir home)
            if ($LASTEXITCODE -ne 0) { throw 'Managed-config log assertions failed' }
        } finally {
            Remove-Item Env:YARD_POLICY_FILE -ErrorAction SilentlyContinue
        }
    })
}
