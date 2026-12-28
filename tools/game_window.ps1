# Agent test window for Nightreign (the owner works beside it): mute / unmute the game's audio session, put its window in the
# bottom-right quarter of the screen, or print the client size the harness scales its clicks to.
#   powershell -NoProfile -File tools\game_window.ps1 quarter|mute|unmute|size
param([string]$Action = "quarter", [string]$Process = "nightreign", [uint32]$AudioPid = 0)
Add-Type -Language CSharp -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class GameWindow {
    [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int w, int hgt, uint flags);
    [DllImport("user32.dll")] public static extern int GetWindowLong(IntPtr h, int i);
    [DllImport("user32.dll")] public static extern int SetWindowLong(IntPtr h, int i, int v);
    [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr h, out RECT r);
    [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
}
[Guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), ComImport] class MMDeviceEnumerator { }
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator { [PreserveSig] int EnumAudioEndpoints(int flow, int mask, out IMMDeviceCollection c); [PreserveSig] int GetDefaultAudioEndpoint(int flow, int role, out IMMDevice dev); }
[Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceCollection { [PreserveSig] int GetCount(out int n); [PreserveSig] int Item(int i, out IMMDevice dev); }
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice { [PreserveSig] int Activate(ref Guid iid, int ctx, IntPtr p, [MarshalAs(UnmanagedType.IUnknown)] out object o); }
[Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioSessionManager2 { int N1(); int N2(); [PreserveSig] int GetSessionEnumerator(out IAudioSessionEnumerator e); }
[Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioSessionEnumerator { [PreserveSig] int GetCount(out int n); [PreserveSig] int GetSession(int i, out IAudioSessionControl2 s); }
[Guid("bfb7ff88-7239-4fc9-8fa2-07c950be9c6d"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioSessionControl2 { int a1(); int a2(); int a3(); int a4(); int a5(); int a6(); int a7(); int a8(); int a9(); int b1(); int b2();
    [PreserveSig] int GetProcessId(out uint pid); }
[Guid("87CE5498-68D6-44E5-9215-6DA47EF883D8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ISimpleAudioVolume { int v1(); int v2(); [PreserveSig] int SetMute(bool mute, ref Guid ctx); }
public static class GameAudio {
    public static int Mute(uint pid, bool mute) {
        var en = (IMMDeviceEnumerator)new MMDeviceEnumerator();
        // every active render device, not just the default one (a mute left on a non-default device persists)
        IMMDeviceCollection col; en.EnumAudioEndpoints(0, 1, out col);
        int nd; col.GetCount(out nd); int muted = 0;
        for (int d = 0; d < nd; d++) {
            IMMDevice dev; if (col.Item(d, out dev) != 0) continue;
            var iid = typeof(IAudioSessionManager2).GUID; object o;
            if (dev.Activate(ref iid, 23, IntPtr.Zero, out o) != 0) continue;
            IAudioSessionEnumerator se; if (((IAudioSessionManager2)o).GetSessionEnumerator(out se) != 0) continue;
            int n; se.GetCount(out n);
            for (int i = 0; i < n; i++) {
                IAudioSessionControl2 s; se.GetSession(i, out s); uint p; s.GetProcessId(out p);
                if (p != pid) continue;
                var ctx = Guid.Empty; ((ISimpleAudioVolume)s).SetMute(mute, ref ctx); muted++;
            }
        }
        return muted;
    }
}
"@
# Windows remembers a per-app mute per audio DEVICE (registry PolicyConfig\PropertyStore, property 5 = VT_BOOL mute).
# The live unmute only reaches sessions on the current default device, so a mute set while another device was the
# default (2026-11-30: the owner's USB headset) survived and the owner's next session came up silent. Clear them all.
function Clear-StoredMute {
    $base = 'HKCU:\Software\Microsoft\Internet Explorer\LowRegistry\Audio\PolicyConfig\PropertyStore'
    if (-not (Test-Path $base)) { return 0 }
    $n = 0
    Get-ChildItem $base | ForEach-Object {
        $d = (Get-ItemProperty $_.PSPath).'(default)'
        if ($d -notmatch "\$Process\.exe|start_protected_game\.exe") { return }
        Get-ChildItem $_.PSPath | ForEach-Object {
            $v = (Get-ItemProperty $_.PSPath).'5'
            if ($v -and $v.Length -ge 10 -and $v[0] -eq 11 -and ($v[8] -ne 0 -or $v[9] -ne 0)) {
                $v[8] = 0; $v[9] = 0
                Set-ItemProperty -Path $_.PSPath -Name '5' -Value ([byte[]]$v) -Type Binary; $n++
            }
        }
    }
    return $n
}
if ($AudioPid) {
    $target = Get-Process -Id $AudioPid -ErrorAction Stop
    if ($target.ProcessName -ne "nightreign" -or $Action -notin "mute","unmute") { exit 1 }
    [GameAudio]::Mute($AudioPid, ($Action -eq "mute"))
    exit
}
$p = Get-Process $Process -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
if ($Action -eq "unmute") { Write-Output ("cleared {0} stored per-device mute(s)" -f (Clear-StoredMute)) }
if (-not $p) { Write-Output "no $Process window"; if ($Action -eq "unmute") { exit 0 }; exit 1 }
$h = $p.MainWindowHandle
switch ($Action) {
    "mute" { Write-Output ("muted {0} audio session(s)" -f [GameAudio]::Mute([uint32]$p.Id, $true)) }
    "unmute" { Write-Output ("unmuted {0} audio session(s)" -f [GameAudio]::Mute([uint32]$p.Id, $false)) }
    "full" {
        # hand the session to the owner: borderless window over the whole primary screen, in front
        # physical pixels: without DPI awareness Windows scaling (125-150 %) shrinks the reported screen size
        Add-Type -Name Dpi -Namespace Win -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetProcessDPIAware(); [DllImport("user32.dll")] public static extern int GetSystemMetrics(int i);'
        [void][Win.Dpi]::SetProcessDPIAware()
        $b = New-Object PSObject -Property @{ X = 0; Y = 0; Width = [Win.Dpi]::GetSystemMetrics(0); Height = [Win.Dpi]::GetSystemMetrics(1) }
        $style = [GameWindow]::GetWindowLong($h, -16)
        [void][GameWindow]::SetWindowLong($h, -16, ($style -band (-bnot 0x00CF0000)) -bor 0x80000000)  # no caption / frame, WS_POPUP
        [void][GameWindow]::SetWindowPos($h, [IntPtr]::Zero, $b.X, $b.Y, $b.Width, $b.Height, 0x0020 -bor 0x0040)
        $sh = New-Object -ComObject WScript.Shell; [void]$sh.AppActivate($p.Id)
        Write-Output ("window {0}x{1} fullscreen" -f $b.Width, $b.Height)
    }
    "size" { $r = New-Object GameWindow+RECT; [void][GameWindow]::GetClientRect($h, [ref]$r); Write-Output ("{0} {1}" -f ($r.R - $r.L), ($r.B - $r.T)) }
    default {
        Add-Type -AssemblyName System.Windows.Forms
        $s = [System.Windows.Forms.Screen]::PrimaryScreen.WorkingArea
        $w = [int]($s.Width / 2); $hh = [int]([System.Windows.Forms.Screen]::PrimaryScreen.Bounds.Height / 2)
        # SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED: no focus change, not topmost
        [void][GameWindow]::SetWindowPos($h, [IntPtr]::Zero, $s.Right - $w, $s.Bottom - $hh, $w, $hh, 0x0004 -bor 0x0010 -bor 0x0020)
        Write-Output ("window {0}x{1} at bottom-right" -f $w, $hh)
    }
}
