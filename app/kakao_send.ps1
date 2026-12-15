param(
    [Parameter(Mandatory=$true)]
    [string]$PayloadPath
)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Stop"

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

Add-Type -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

public static class KakaoWin32 {
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);
    [DllImport("user32.dll")] public static extern bool AttachThreadInput(uint idAttach, uint idAttachTo, bool fAttach);
    [DllImport("kernel32.dll")] public static extern uint GetCurrentThreadId();
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr hWnd, StringBuilder lpString, int nMaxCount);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetClassName(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc lpEnumFunc, IntPtr lParam);
    [DllImport("user32.dll")] public static extern bool EnumChildWindows(IntPtr hWndParent, EnumProc lpEnumFunc, IntPtr lParam);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int X, int Y);
    [DllImport("user32.dll")] public static extern void mouse_event(uint dwFlags, uint dx, uint dy, uint dwData, UIntPtr dwExtraInfo);
    [DllImport("user32.dll")] public static extern void keybd_event(byte bVk, byte bScan, uint dwFlags, UIntPtr dwExtraInfo);
    [DllImport("user32.dll")] public static extern short GetAsyncKeyState(int vKey);

    public delegate bool EnumProc(IntPtr hWnd, IntPtr lParam);

    [StructLayout(LayoutKind.Sequential)]
    public struct RECT { public int Left, Top, Right, Bottom; }

    public static string GetText(IntPtr hWnd) {
        if (hWnd == IntPtr.Zero) return "";
        var sb = new StringBuilder(512);
        GetWindowText(hWnd, sb, sb.Capacity);
        return sb.ToString().Trim();
    }

    public static string GetClass(IntPtr hWnd) {
        if (hWnd == IntPtr.Zero) return "";
        var sb = new StringBuilder(256);
        GetClassName(hWnd, sb, sb.Capacity);
        return sb.ToString();
    }

    public static IntPtr FindRoom(string roomName) {
        string target = (roomName ?? "").Trim();
        if (string.IsNullOrEmpty(target)) return IntPtr.Zero;
        IntPtr exact = IntPtr.Zero;
        IntPtr partial = IntPtr.Zero;
        EnumWindows((hWnd, lParam) => {
            if (!IsWindowVisible(hWnd)) return true;
            string cls = GetClass(hWnd);
            if (!cls.StartsWith("EVA_Window", StringComparison.OrdinalIgnoreCase) &&
                cls.IndexOf("kakao", StringComparison.OrdinalIgnoreCase) < 0)
                return true;
            string title = GetText(hWnd);
            if (string.IsNullOrEmpty(title) || title == "카카오톡" || title == "KakaoTalk")
                return true;
            if (string.Equals(title, target, StringComparison.OrdinalIgnoreCase)) {
                exact = hWnd;
                return false;
            }
            if (partial == IntPtr.Zero && title.IndexOf(target, StringComparison.OrdinalIgnoreCase) >= 0) {
                partial = hWnd;
            }
            return true;
        }, IntPtr.Zero);
        return exact != IntPtr.Zero ? exact : partial;
    }

    public static bool FocusWindow(IntPtr hWnd, int retries = 4) {
        for (int i = 0; i < retries; i++) {
            if (GetForegroundWindow() == hWnd) return true;
            IntPtr fg = GetForegroundWindow();
            uint dummy;
            uint fgTid = fg != IntPtr.Zero ? GetWindowThreadProcessId(fg, out dummy) : 0;
            uint curTid = GetCurrentThreadId();
            uint tgtTid = GetWindowThreadProcessId(hWnd, out dummy);
            bool attachedFg = false;
            try {
                keybd_event(0x12, 0, 0, UIntPtr.Zero); // VK_MENU down
                if (fgTid != 0 && fgTid != curTid)
                    attachedFg = AttachThreadInput(curTid, fgTid, true);
                ShowWindow(hWnd, 9); // SW_RESTORE
                BringWindowToTop(hWnd);
                SetForegroundWindow(hWnd);
                if (tgtTid != 0 && tgtTid != curTid) {
                    AttachThreadInput(curTid, tgtTid, true);
                    SetForegroundWindow(hWnd);
                    AttachThreadInput(curTid, tgtTid, false);
                }
            } finally {
                keybd_event(0x12, 0, 2, UIntPtr.Zero); // VK_MENU up
                if (attachedFg)
                    AttachThreadInput(curTid, fgTid, false);
            }
            System.Threading.Thread.Sleep(200);
            if (GetForegroundWindow() == hWnd) return true;
        }
        return GetForegroundWindow() == hWnd;
    }

    public static void SendCtrlV() {
        keybd_event(0x11, 0, 0, UIntPtr.Zero); // VK_CONTROL down
        System.Threading.Thread.Sleep(30);
        keybd_event(0x56, 0, 0, UIntPtr.Zero); // 'V' down
        System.Threading.Thread.Sleep(35);
        keybd_event(0x56, 0, 2, UIntPtr.Zero); // 'V' up
        System.Threading.Thread.Sleep(30);
        keybd_event(0x11, 0, 2, UIntPtr.Zero); // VK_CONTROL up
    }

    public static void SendEnter() {
        keybd_event(0x0D, 0, 0, UIntPtr.Zero); // VK_RETURN down
        System.Threading.Thread.Sleep(35);
        keybd_event(0x0D, 0, 2, UIntPtr.Zero); // VK_RETURN up
    }

    public static void LeftClick(int x, int y) {
        SetCursorPos(x, y);
        System.Threading.Thread.Sleep(40);
        mouse_event(0x0002, 0, 0, 0, UIntPtr.Zero);
        System.Threading.Thread.Sleep(35);
        mouse_event(0x0004, 0, 0, 0, UIntPtr.Zero);
    }

    public static void ClickSendOnPopup(IntPtr popupHwnd, int attempt) {
        IntPtr btn = IntPtr.Zero;
        EnumChildWindows(popupHwnd, (child, lp) => {
            if (!IsWindowVisible(child)) return true;
            string t = GetText(child);
            if (t.Contains("전송") && !t.Contains("파일 전송")) {
                btn = child;
                return false;
            }
            return true;
        }, IntPtr.Zero);

        RECT r;
        if (btn != IntPtr.Zero && GetWindowRect(btn, out r)) {
            LeftClick((r.Left + r.Right) / 2, (r.Top + r.Bottom) / 2);
            return;
        }
        if (!GetWindowRect(popupHwnd, out r)) return;
        int w = r.Right - r.Left;
        int h = r.Bottom - r.Top;
        if (w <= 0 || h <= 0) return;
        if (attempt == 0) {
            LeftClick(r.Left + (w / 2), r.Bottom - 48);
        } else if (attempt == 1) {
            LeftClick(r.Left + (w / 2), r.Bottom - 68);
        } else if (attempt == 2) {
            LeftClick(r.Right - 85, r.Bottom - 48);
        } else {
            LeftClick(r.Right - 95, r.Bottom - 68);
        }
    }

    public static void FocusInputInChat(IntPtr chatHwnd) {
        IntPtr edit = IntPtr.Zero;
        EnumChildWindows(chatHwnd, (child, lp) => {
            if (!IsWindowVisible(child)) return true;
            string cls = GetClass(child);
            if (cls.IndexOf("RICHEDIT", StringComparison.OrdinalIgnoreCase) >= 0) {
                edit = child;
                return false;
            }
            return true;
        }, IntPtr.Zero);
        if (edit != IntPtr.Zero) {
            RECT r;
            if (GetWindowRect(edit, out r) && (r.Right - r.Left) > 20 && (r.Bottom - r.Top) > 10) {
                LeftClick((r.Left + r.Right) / 2, (r.Top + r.Bottom) / 2);
                System.Threading.Thread.Sleep(80);
            }
        }
    }

    public static IntPtr FindPopupWindow(IntPtr chatHwnd) {
        uint chatPid;
        GetWindowThreadProcessId(chatHwnd, out chatPid);
        IntPtr fg = GetForegroundWindow();
        if (fg != IntPtr.Zero && fg != chatHwnd) {
            uint fgPid;
            GetWindowThreadProcessId(fg, out fgPid);
            if (fgPid == chatPid) return fg;
        }
        IntPtr found = IntPtr.Zero;
        EnumWindows((hWnd, lp) => {
            if (hWnd == chatHwnd || !IsWindowVisible(hWnd)) return true;
            uint pid;
            GetWindowThreadProcessId(hWnd, out pid);
            if (pid != chatPid) return true;
            string cls = GetClass(hWnd);
            string t = GetText(hWnd);
            if (cls == "#32770" || t.Contains("전송") || t.Contains("파일") || t.Contains("사진") || t.Contains("이미지") ||
                (cls.StartsWith("EVA_Window", StringComparison.OrdinalIgnoreCase) && string.IsNullOrEmpty(t))) {
                found = hWnd;
                return false;
            }
            return true;
        }, IntPtr.Zero);
        return found;
    }

    public static bool IsEscPressed() {
        return (GetAsyncKeyState(0x1B) & 0x8000) != 0;
    }
}
"@

[void][KakaoWin32]::SetProcessDPIAware()
$script:Utf8Out = New-Object System.IO.StreamWriter([Console]::OpenStandardOutput(), (New-Object System.Text.UTF8Encoding($false)))
$script:Utf8Out.AutoFlush = $true

function Emit-Event($obj) {
    $json = $obj | ConvertTo-Json -Compress
    $script:Utf8Out.WriteLine($json)
}

try {
    $raw = Get-Content -Raw -Encoding UTF8 $PayloadPath
    $data = $raw | ConvertFrom-Json
    $room = [string]$data.room
    $stopFile = [string]$data.stopFile
    $items = @($data.items)

    $chatHwnd = [KakaoWin32]::FindRoom($room)
    if ($chatHwnd -eq [IntPtr]::Zero) {
        Emit-Event @{ state = "error"; message = "카카오톡 채팅방 '$room' 창을 찾지 못했습니다. 방이 열려 있는지 확인해 주세요." }
        exit 1
    }

    if (-not [KakaoWin32]::FocusWindow($chatHwnd, 5)) {
        $fgTitle = [KakaoWin32]::GetText([KakaoWin32]::GetForegroundWindow())
        Emit-Event @{ state = "error"; message = "채팅방 '$room' 을(를) 맨 앞으로 올리지 못했습니다 (현재 앞 창: '$fgTitle')." }
        exit 1
    }
    Start-Sleep -Milliseconds 350

    $sentText = 0
    $sentImages = 0

    for ($idx = 0; $idx -lt $items.Count; $idx++) {
        $item = $items[$idx]
        $num = [int]$item.number

        if ($stopFile -and (Test-Path $stopFile)) {
            Emit-Event @{ state = "stopped"; message = "사용자 요청으로 발송을 중단했습니다."; sentText = $sentText; sentImages = $sentImages }
            exit 0
        }
        if ([KakaoWin32]::IsEscPressed()) {
            Emit-Event @{ state = "stopped"; message = "ESC 키로 발송을 중단했습니다."; sentText = $sentText; sentImages = $sentImages }
            exit 0
        }

        if (-not [KakaoWin32]::FocusWindow($chatHwnd, 4)) {
            $fgTitle = [KakaoWin32]::GetText([KakaoWin32]::GetForegroundWindow())
            Emit-Event @{ state = "error"; message = "대상 채팅방에서 다른 창('$fgTitle')으로 이동해 발송을 중단했습니다."; sentText = $sentText; sentImages = $sentImages }
            exit 1
        }
        [KakaoWin32]::FocusInputInChat($chatHwnd)
        Start-Sleep -Milliseconds 180

        if ($null -ne $item.text -and [string]$item.text -ne "") {
            $body = ([string]$item.text).Trim()
            if ($body -ne "") {
                $copied = $false
                for ($r = 0; $r -lt 5; $r++) {
                    try {
                        [System.Windows.Forms.Clipboard]::SetText($body)
                        $copied = $true
                        break
                    } catch { Start-Sleep -Milliseconds 100 }
                }
                if (-not $copied) { throw "클립보드 텍스트 복사 실패 ($num번)" }
                Start-Sleep -Milliseconds 250
                [KakaoWin32]::SendCtrlV()
                Start-Sleep -Milliseconds 400
                [KakaoWin32]::SendEnter()
                $sentText++
                Emit-Event @{ state = "sending"; item = $num; sentText = $sentText; sentImages = $sentImages; phase = "문구 발송"; message = "${num}번 문구 발송 (${sentText}건)" }
                Start-Sleep -Milliseconds 1200
            }
        }
        elseif ($null -ne $item.paths) {
            $rawPaths = @($item.paths)
            $paths = @($rawPaths | ForEach-Object { [System.IO.Path]::GetFullPath([string]$_) } | Where-Object { Test-Path -LiteralPath $_ })
            if ($paths.Count -eq 0) {
                Emit-Event @{ state = "error"; item = $num; message = "${num}번째 사진 파일을 찾지 못했습니다 (경로 $($rawPaths.Count)개)." }
                exit 1
            }
            $sc = New-Object System.Collections.Specialized.StringCollection
            foreach ($p in $paths) { [void]$sc.Add($p) }
            $copied = $false
            for ($r = 0; $r -lt 5; $r++) {
                try {
                    [System.Windows.Forms.Clipboard]::SetFileDropList($sc)
                    if ([System.Windows.Forms.Clipboard]::ContainsFileDropList()) {
                        $copied = $true
                        break
                    }
                } catch { Start-Sleep -Milliseconds 100 }
            }
            if (-not $copied) { throw "클립보드 사진 복사 실패 (${num}번째)" }
            Start-Sleep -Milliseconds 300
            [KakaoWin32]::SendCtrlV()

            # 팝업 대기 (최대 4초)
            $popupHwnd = [IntPtr]::Zero
            $waited = 0
            while ($waited -lt 4000) {
                if ([KakaoWin32]::IsEscPressed()) {
                    Emit-Event @{ state = "stopped"; message = "ESC 키로 발송을 중단했습니다."; sentText = $sentText; sentImages = $sentImages }
                    exit 0
                }
                $popupHwnd = [KakaoWin32]::FindPopupWindow($chatHwnd)
                if ($popupHwnd -ne [IntPtr]::Zero) {
                    break
                }
                if ($waited -eq 1200) {
                    # Ctrl+V가 안 먹혔으면 1회 재시도
                    [KakaoWin32]::SendCtrlV()
                }
                Start-Sleep -Milliseconds 80
                $waited += 80
            }

            if ($popupHwnd -ne [IntPtr]::Zero) {
                [void][KakaoWin32]::FocusWindow($popupHwnd, 2)
                Start-Sleep -Milliseconds 700
                [KakaoWin32]::SendEnter()
                Start-Sleep -Milliseconds 450

                for ($att = 0; $att -lt 4; $att++) {
                    if (-not [KakaoWin32]::IsWindowVisible($popupHwnd)) {
                        break
                    }
                    [KakaoWin32]::ClickSendOnPopup($popupHwnd, $att)
                    Start-Sleep -Milliseconds 450
                }

                $closeWait = 0
                while ($closeWait -lt 4500) {
                    if (-not [KakaoWin32]::IsWindowVisible($popupHwnd)) { break }
                    Start-Sleep -Milliseconds 80
                    $closeWait += 80
                }
                if ([KakaoWin32]::IsWindowVisible($popupHwnd)) {
                    Emit-Event @{ state = "error"; message = "${num}번째 사진 전송 팝업이 닫히지 않아 중단했습니다."; sentText = $sentText; sentImages = $sentImages }
                    exit 1
                }
            } else {
                Emit-Event @{ state = "error"; message = "${num}번째 사진 전송 팝업이 뜨지 않았습니다 (사진 $($paths.Count)장)."; sentText = $sentText; sentImages = $sentImages }
                exit 1
            }

            $sentImages += $paths.Count
            Emit-Event @{ state = "sending"; item = $num; sentText = $sentText; sentImages = $sentImages; phase = "사진 발송"; message = "${num}번째 사진 ${($paths.Count)}장 발송 (누계 ${sentImages}장)" }

            [void][KakaoWin32]::FocusWindow($chatHwnd, 4)
            $waitMs = 2200 + ($paths.Count * 350)
            Start-Sleep -Milliseconds $waitMs
        }
    }

    Emit-Event @{ state = "done"; sentText = $sentText; sentImages = $sentImages; phase = "완료"; message = "'$room' 발송 완료 (문구 ${sentText}건, 사진 ${sentImages}장)" }
    exit 0
}
catch {
    Emit-Event @{ state = "error"; message = $_.Exception.Message }
    exit 1
}
