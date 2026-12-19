using System;
using System.Runtime.InteropServices;

// Windows PowerShell 5.1's managed UIA schema predates these property IDs.
// Read them from the same HWND through the system's native UIA client.
public static class NativeUiaProperties {
    const int RuntimeId = 30000;
    const int ControlType = 30003;
    const int Name = 30005;
    const int Descendants = 4;
    public const int AriaRole = 30101;
    public const int LiveSetting = 30135;
    public const int PositionInSet = 30152;
    public const int SizeOfSet = 30153;

    static bool RuntimeIdMatches(object value, int[] expected) {
        if (expected == null || expected.Length == 0) return false;
        var array = value as Array;
        if (array == null || array.Length != expected.Length) return false;
        for (int i = 0; i < expected.Length; i++) {
            if (Convert.ToInt32(array.GetValue(i)) != expected[i]) return false;
        }
        return true;
    }

    public static string ReadDescription(IntPtr hwnd, string name) {
        var client = (IAutomation)Activator.CreateInstance(Type.GetTypeFromCLSID(new Guid("ff48dba4-60ef-4201-aa87-54103eef594e")));
        var root = client.ElementFromHandle(hwnd);
        var elements = root.FindAll(Descendants, client.CreatePropertyCondition(Name, name));
        for (int i = 0; i < elements.Length; i++) {
            var element = elements.GetElement(i);
            if (Convert.ToInt32(element.GetCurrentPropertyValue(ControlType)) == 50007) {
                return element.GetCurrentPropertyValue(30159) as string ?? "";
            }
        }
        return "";
    }

    public static object[] ReadForElement(IntPtr hwnd, string name, int[] runtimeId, int controlTypeId, params int[] properties) {
        var clsid = new Guid("ff48dba4-60ef-4201-aa87-54103eef594e");
        var client = (IAutomation)Activator.CreateInstance(Type.GetTypeFromCLSID(clsid));
        var window = client.ElementFromHandle(hwnd);
        var elements = window.FindAll(Descendants, client.CreatePropertyCondition(Name, name));
        IElement matched = null;
        IElement fallback = null;
        if (elements != null) {
            for (int i = 0; i < elements.Length; i++) {
                var candidate = elements.GetElement(i);
                if (runtimeId != null && runtimeId.Length > 0 &&
                    RuntimeIdMatches(candidate.GetCurrentPropertyValue(RuntimeId), runtimeId)) {
                    matched = candidate;
                    break;
                }
                if (fallback == null) {
                    if (controlTypeId == 0) {
                        fallback = candidate;
                    } else {
                        var ct = candidate.GetCurrentPropertyValue(ControlType);
                        if (ct != null && Convert.ToInt32(ct) == controlTypeId) {
                            fallback = candidate;
                        }
                    }
                }
            }
        }
        var element = matched ?? fallback;
        var values = new object[properties.Length];
        if (element != null) {
            for (int index = 0; index < properties.Length; index++) {
                var value = element.GetCurrentPropertyValue(properties[index]);
                if (value is int || value is string) values[index] = value;
            }
        }
        return values;
    }

    public static object[] Read(IntPtr hwnd, string name, params int[] properties) {
        return ReadForElement(hwnd, name, null, 0, properties);
    }

    // Keep the intervening slots in SDK order. The placeholders are never called.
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
        void GetRawViewWalker();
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
        IElementArray FindAll(int scope, ICondition condition);
        void FindFirstBuildCache();
        void FindAllBuildCache();
        void BuildUpdatedCache();
        [return: MarshalAs(UnmanagedType.Struct)]
        object GetCurrentPropertyValue(int id);
    }

    [ComImport, Guid("352ffba8-0973-437c-a61f-f64cafd81df9"),
     InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ICondition {}

    [ComImport, Guid("14314595-b4bc-4055-95f2-58f2e42c9855"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IElementArray {
        int Length { get; }
        IElement GetElement(int index);
    }
}
