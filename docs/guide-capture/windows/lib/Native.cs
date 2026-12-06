// Win32 helpers for the guide capture scripts. Plain C# 5 so Windows
// PowerShell 5.1 can compile it with Add-Type.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using System.Text;

namespace FerryCapture
{
    [StructLayout(LayoutKind.Sequential)]
    public struct RECT { public int Left, Top, Right, Bottom; }

    public class WindowInfo
    {
        public long Handle;
        public uint ProcessId;
        public string Title;
        public string ClassName;
        public bool Visible;
        public int X, Y, Width, Height;
    }

    public static class Native
    {
        delegate bool EnumProc(IntPtr h, IntPtr l);
        [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc p, IntPtr l);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
        [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
        [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
        [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out RECT r);
        [DllImport("dwmapi.dll")] static extern int DwmGetWindowAttribute(IntPtr h, int attr, out RECT r, int size);
        [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr h, IntPtr hdc, uint flags);
        [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
        [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int cmd);
        [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int w, int cx, uint flags);
        [DllImport("user32.dll")] static extern bool SetCursorPos(int x, int y);
        [DllImport("user32.dll")] static extern bool GetCursorPos(out POINT p);
        [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, uint msg, IntPtr w, IntPtr l);
        [DllImport("user32.dll")] static extern int GetSystemMetrics(int i);
        [DllImport("user32.dll")] static extern uint GetDpiForWindow(IntPtr h);
        [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr v);
        [DllImport("user32.dll")] static extern bool GetLastInputInfo(ref LASTINPUTINFO i);
        [DllImport("user32.dll")] static extern uint SendInput(uint n, INPUT[] inputs, int size);
        [DllImport("user32.dll")] static extern short VkKeyScan(char c);

        [StructLayout(LayoutKind.Sequential)] public struct POINT { public int X, Y; }
        [StructLayout(LayoutKind.Sequential)] struct LASTINPUTINFO { public uint cbSize; public uint dwTime; }
        [StructLayout(LayoutKind.Sequential)] struct MOUSEINPUT { public int dx, dy; public uint mouseData, flags, time; public IntPtr extra; }
        [StructLayout(LayoutKind.Sequential)] struct KEYBDINPUT { public ushort vk, scan; public uint flags, time; public IntPtr extra; }
        [StructLayout(LayoutKind.Explicit)] struct INPUTUNION
        {
            [FieldOffset(0)] public MOUSEINPUT mi;
            [FieldOffset(0)] public KEYBDINPUT ki;
        }
        [StructLayout(LayoutKind.Sequential)] struct INPUT { public uint type; public INPUTUNION u; }

        const int DWMWA_EXTENDED_FRAME_BOUNDS = 9;

        // Make this process per-monitor DPI aware (v2) so every coordinate is a real pixel.
        public static bool MakeDpiAware()
        {
            try { return SetProcessDpiAwarenessContext(new IntPtr(-4)); } catch { return false; }
        }

        public static List<WindowInfo> ListWindows()
        {
            var list = new List<WindowInfo>();
            EnumWindows(delegate(IntPtr h, IntPtr l)
            {
                var w = new WindowInfo();
                w.Handle = h.ToInt64();
                var t = new StringBuilder(512); GetWindowText(h, t, 512); w.Title = t.ToString();
                var c = new StringBuilder(256); GetClassName(h, c, 256); w.ClassName = c.ToString();
                uint pid; GetWindowThreadProcessId(h, out pid); w.ProcessId = pid;
                w.Visible = IsWindowVisible(h);
                RECT r; if (GetFrameRect(h, out r)) { w.X = r.Left; w.Y = r.Top; w.Width = r.Right - r.Left; w.Height = r.Bottom - r.Top; }
                list.Add(w);
                return true;
            }, IntPtr.Zero);
            return list;
        }

        // The visible frame of a window (no invisible resize border, no shadow).
        public static bool GetFrameRect(IntPtr h, out RECT r)
        {
            if (DwmGetWindowAttribute(h, DWMWA_EXTENDED_FRAME_BOUNDS, out r, Marshal.SizeOf(typeof(RECT))) == 0) return true;
            return GetWindowRect(h, out r);
        }

        public static uint WindowDpi(long h) { try { return GetDpiForWindow(new IntPtr(h)); } catch { return 96; } }

        public static void Focus(long h) { ShowWindow(new IntPtr(h), 9); SetForegroundWindow(new IntPtr(h)); }
        public static void Minimize(long h) { ShowWindow(new IntPtr(h), 6); }
        public static void Move(long h, int x, int y, int w, int hgt)
        {
            ShowWindow(new IntPtr(h), 9);
            SetWindowPos(new IntPtr(h), IntPtr.Zero, x, y, w, hgt, 0x0004 | 0x0010);
        }
        public static void CloseWindow(long h) { PostMessage(new IntPtr(h), 0x0010, IntPtr.Zero, IntPtr.Zero); }

        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr SendMessageTimeout(IntPtr h, uint msg, IntPtr w, string l, uint flags, uint timeout, out IntPtr result);
        // Tell running programs that a setting (for example the colour mode) changed.
        public static void BroadcastSettingChange(string area)
        {
            IntPtr r; SendMessageTimeout(new IntPtr(0xFFFF), 0x001A, IntPtr.Zero, area, 2, 2000, out r);
        }

        [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
        // The window that has the keyboard focus, described like the ones ListWindows returns
        // (works for Start and Search too, which EnumWindows does not list).
        public static WindowInfo Foreground()
        {
            IntPtr h = GetForegroundWindow();
            if (h == IntPtr.Zero) return null;
            var w = new WindowInfo();
            w.Handle = h.ToInt64();
            var t = new StringBuilder(512); GetWindowText(h, t, 512); w.Title = t.ToString();
            var c = new StringBuilder(256); GetClassName(h, c, 256); w.ClassName = c.ToString();
            uint pid; GetWindowThreadProcessId(h, out pid); w.ProcessId = pid;
            w.Visible = true;
            RECT r; if (GetFrameRect(h, out r)) { w.X = r.Left; w.Y = r.Top; w.Width = r.Right - r.Left; w.Height = r.Bottom - r.Top; }
            return w;
        }

        public static int ScreenWidth() { return GetSystemMetrics(0); }
        public static int ScreenHeight() { return GetSystemMetrics(1); }

        public static Bitmap CaptureRect(int x, int y, int w, int h)
        {
            var bmp = new Bitmap(w, h, PixelFormat.Format32bppArgb);
            using (var g = Graphics.FromImage(bmp))
                g.CopyFromScreen(x, y, 0, 0, new Size(w, h), CopyPixelOperation.SourceCopy);
            return bmp;
        }

        // Screen copy of the window's frame; needs the window on top.
        public static Bitmap CaptureWindowFromScreen(long handle, int pad)
        {
            RECT r; GetFrameRect(new IntPtr(handle), out r);
            int x = Math.Max(0, r.Left - pad), y = Math.Max(0, r.Top - pad);
            int w = Math.Min(ScreenWidth() - x, r.Right - r.Left + 2 * pad);
            int h = Math.Min(ScreenHeight() - y, r.Bottom - r.Top + 2 * pad);
            return CaptureRect(x, y, w, h);
        }

        // PrintWindow copy: works even when the window is covered.
        public static Bitmap CaptureWindowPrint(long handle)
        {
            RECT r; GetWindowRect(new IntPtr(handle), out r);
            int w = r.Right - r.Left, h = r.Bottom - r.Top;
            var bmp = new Bitmap(w, h, PixelFormat.Format32bppArgb);
            using (var g = Graphics.FromImage(bmp))
            {
                IntPtr hdc = g.GetHdc();
                try { PrintWindow(new IntPtr(handle), hdc, 2); } finally { g.ReleaseHdc(hdc); }
            }
            return bmp;
        }

        // ---- input ----
        public static uint LastInputTick()
        {
            var i = new LASTINPUTINFO(); i.cbSize = (uint)Marshal.SizeOf(typeof(LASTINPUTINFO));
            GetLastInputInfo(ref i); return i.dwTime;
        }
        public static uint TickNow() { return (uint)Environment.TickCount; }

        public static void CursorPos(out int x, out int y) { POINT p; GetCursorPos(out p); x = p.X; y = p.Y; }
        public static void SetCursor(int x, int y) { SetCursorPos(x, y); }

        static void Send(INPUT i) { SendInput(1, new INPUT[] { i }, Marshal.SizeOf(typeof(INPUT))); }

        public static void MouseButton(bool left, bool down)
        {
            var i = new INPUT(); i.type = 0;
            i.u.mi.flags = left ? (down ? 0x0002u : 0x0004u) : (down ? 0x0008u : 0x0010u);
            Send(i);
        }
        public static void Key(ushort vk, bool down)
        {
            var i = new INPUT(); i.type = 1;
            i.u.ki.vk = vk; i.u.ki.flags = down ? 0u : 0x0002u;
            Send(i);
        }
        public static void UnicodeChar(char c)
        {
            var d = new INPUT(); d.type = 1; d.u.ki.scan = c; d.u.ki.flags = 0x0004;
            var u = new INPUT(); u.type = 1; u.u.ki.scan = c; u.u.ki.flags = 0x0004 | 0x0002;
            Send(d); Send(u);
        }
    }

    // Records a screen region to numbered JPEG frames, pointer included. Used because
    // some PCs (Smart App Control) refuse to run a downloaded ffmpeg.exe; the frames
    // are encoded elsewhere. Frames are taken on a timer; Stop reports the real rate.
    public class Recorder
    {
        [DllImport("user32.dll")] static extern bool GetCursorInfo(ref CURSORINFO ci);
        [DllImport("user32.dll")] static extern bool DrawIconEx(IntPtr hdc, int x, int y, IntPtr icon, int w, int h, uint step, IntPtr br, uint flags);
        [DllImport("user32.dll")] static extern bool GetIconInfo(IntPtr icon, out ICONINFO info);
        [DllImport("gdi32.dll")] static extern bool DeleteObject(IntPtr o);
        [StructLayout(LayoutKind.Sequential)] struct CURSORINFO { public int cbSize, flags; public IntPtr hCursor; public int x, y; }
        [StructLayout(LayoutKind.Sequential)] struct ICONINFO { public bool fIcon; public int xHot, yHot; public IntPtr mask, color; }

        System.Threading.Thread thread;
        volatile bool stop;
        public int Frames;
        public double Seconds;
        public string Error;

        public void Start(int x, int y, int w, int h, string dir, int fps)
        {
            System.IO.Directory.CreateDirectory(dir);
            var codec = null as System.Drawing.Imaging.ImageCodecInfo;
            foreach (var c in System.Drawing.Imaging.ImageCodecInfo.GetImageEncoders()) if (c.MimeType == "image/jpeg") codec = c;
            var ep = new System.Drawing.Imaging.EncoderParameters(1);
            ep.Param[0] = new System.Drawing.Imaging.EncoderParameter(System.Drawing.Imaging.Encoder.Quality, 90L);
            stop = false; Frames = 0; Error = null;
            thread = new System.Threading.Thread(delegate()
            {
                var sw = System.Diagnostics.Stopwatch.StartNew();
                try
                {
                    while (!stop)
                    {
                        long due = (long)Frames * 1000 / fps;
                        if (sw.ElapsedMilliseconds < due) { System.Threading.Thread.Sleep(2); continue; }
                        using (var bmp = new Bitmap(w, h, PixelFormat.Format32bppRgb))
                        {
                            using (var g = Graphics.FromImage(bmp))
                            {
                                g.CopyFromScreen(x, y, 0, 0, new Size(w, h), CopyPixelOperation.SourceCopy);
                                var ci = new CURSORINFO(); ci.cbSize = Marshal.SizeOf(typeof(CURSORINFO));
                                if (GetCursorInfo(ref ci) && (ci.flags & 1) != 0)
                                {
                                    ICONINFO ii; int hx = 0, hy = 0;
                                    if (GetIconInfo(ci.hCursor, out ii)) { hx = ii.xHot; hy = ii.yHot; if (ii.mask != IntPtr.Zero) DeleteObject(ii.mask); if (ii.color != IntPtr.Zero) DeleteObject(ii.color); }
                                    IntPtr hdc = g.GetHdc();
                                    try { DrawIconEx(hdc, ci.x - x - hx, ci.y - y - hy, ci.hCursor, 0, 0, 0, IntPtr.Zero, 3); }
                                    finally { g.ReleaseHdc(hdc); }
                                }
                            }
                            bmp.Save(System.IO.Path.Combine(dir, string.Format("f{0:D5}.jpg", Frames)), codec, ep);
                        }
                        Frames++;
                    }
                }
                catch (Exception e) { Error = e.Message; }
                Seconds = sw.Elapsed.TotalSeconds;
            });
            thread.IsBackground = true; thread.Start();
        }

        public void Stop() { stop = true; if (thread != null) thread.Join(10000); }
    }
}
