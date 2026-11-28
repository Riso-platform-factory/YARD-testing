using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Text;

public static class NativeTrayMenu
{
    const uint ByPosition = 0x0400;
    const uint Separator = 0x0800;

    [StructLayout(LayoutKind.Sequential)]
    public struct Rect { public int Left, Top, Right, Bottom; }

    [StructLayout(LayoutKind.Sequential)]
    struct MenuBarInfo
    {
        public uint Size;
        public Rect Bounds;
        public IntPtr Menu, MenuWindow;
        public uint FocusFlags;
    }

    [DllImport("user32.dll")]
    static extern bool GetMenuBarInfo(IntPtr window, int objectId, int item, ref MenuBarInfo info);
    [DllImport("user32.dll", SetLastError = true)]
    static extern int GetMenuItemCount(IntPtr menu);
    [DllImport("user32.dll")]
    static extern uint GetMenuState(IntPtr menu, uint item, uint flags);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int GetMenuString(IntPtr menu, uint item, StringBuilder label, int capacity, uint flags);
    [DllImport("user32.dll")]
    public static extern IntPtr GetSubMenu(IntPtr menu, int item);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool GetMenuItemRect(IntPtr window, IntPtr menu, uint item, out Rect rect);
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")]
    static extern void mouse_event(uint flags, uint x, uint y, uint data, UIntPtr extra);

    public static IntPtr FromWindow(IntPtr window)
    {
        var info = new MenuBarInfo { Size = (uint)Marshal.SizeOf(typeof(MenuBarInfo)) };
        const int ObjIdClient = -4;
        return GetMenuBarInfo(window, ObjIdClient, 0, ref info) ? info.Menu : IntPtr.Zero;
    }

    public static string[] Labels(IntPtr menu)
    {
        int count = GetMenuItemCount(menu);
        if (count < 0) throw new Win32Exception();
        var labels = new string[count];
        for (uint item = 0; item < count; item++)
        {
            uint state = GetMenuState(menu, item, ByPosition);
            // A submenu can encode its item count in the separator flag's byte.
            if ((state & Separator) != 0 && GetSubMenu(menu, (int)item) == IntPtr.Zero)
            {
                labels[item] = "<separator>";
            }
            else
            {
                var label = new StringBuilder(256);
                GetMenuString(menu, item, label, label.Capacity, ByPosition);
                labels[item] = label.ToString();
            }
        }
        return labels;
    }

    public static Rect ItemRect(IntPtr menu, uint item)
    {
        Rect rect;
        if (!GetMenuItemRect(IntPtr.Zero, menu, item, out rect))
            throw new Win32Exception();
        return rect;
    }

    public static void RightClick(int x, int y)
    {
        if (!SetCursorPos(x, y)) throw new Win32Exception();
        mouse_event(0x0008, 0, 0, 0, UIntPtr.Zero);
        mouse_event(0x0010, 0, 0, 0, UIntPtr.Zero);
    }
}
