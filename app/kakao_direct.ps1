param(
    [Parameter(Mandatory = $true)][string]$PayloadPath
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;

public class WinKakao {
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);
    public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr hWnd, StringBuilder lpString, int nMaxCount);
    [DllImport("user32.dll")] public static extern int GetWindowTextLength(IntPtr hWnd);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetClassName(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int X, int Y);
    [DllImport("user32.dll")] public static extern void mouse_event(uint dwFlags, uint dx, uint dy, uint dwData, UIntPtr dwExtraInfo);
    [DllImport("user32.dll")] public static extern void keybd_event(byte bVk, byte bScan, uint dwFlags, UIntPtr dwExtraInfo);
    [DllImport("user32.dll")] public static extern bool AttachThreadInput(uint idAttach, uint idAttachTo, bool fAttach);
    [DllImport("kernel32.dll")] public static extern uint GetCurrentThreadId();

    [StructLayout(LayoutKind.Sequential)]
    public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }

    public static void SendCtrlV() {
        keybd_event(0x11, 0, 0, UIntPtr.Zero); // VK_CONTROL down
        System.Threading.Thread.Sleep(30);
        keybd_event(0x56, 0, 0, UIntPtr.Zero); // V down
        System.Threading.Thread.Sleep(30);
        keybd_event(0x56, 0, 2, UIntPtr.Zero); // V up
        System.Threading.Thread.Sleep(30);
        keybd_event(0x11, 0, 2, UIntPtr.Zero); // VK_CONTROL up
    }

    public static void SendEnter() {
        keybd_event(0x0D, 0, 0, UIntPtr.Zero); // VK_RETURN down
        System.Threading.Thread.Sleep(40);
        keybd_event(0x0D, 0, 2, UIntPtr.Zero); // VK_RETURN up
    }

    public static void ClickAt(int x, int y) {
        SetCursorPos(x, y);
        System.Threading.Thread.Sleep(40);
        mouse_event(0x0002, 0, 0, 0, UIntPtr.Zero); // LEFTDOWN
        System.Threading.Thread.Sleep(30);
        mouse_event(0x0004, 0, 0, 0, UIntPtr.Zero); // LEFTUP
    }
}
"@

function Emit-Json($obj) {
    $json = $obj | ConvertTo-Json -Compress -Depth 4
    [Console]::Out.WriteLine($json)
    [Console]::Out.Flush()
}

function Get-KakaoPids {
    $set = New-Object System.Collections.Generic.HashSet[uint32]
    foreach ($p in (Get-Process -Name "KakaoTalk" -ErrorAction SilentlyContinue)) {
        [void]$set.Add([uint32]$p.Id)
    }
    return $set
}

function Find-RoomHwnd([string]$RoomName) {
    $pids = Get-KakaoPids
    $found = [IntPtr]::Zero
    $target = $RoomName.Trim()
    $cb = [WinKakao+EnumWindowsProc]{
        param($hWnd, $lParam)
        if (-not [WinKakao]::IsWindowVisible($hWnd)) { return $true }
        $pidVal = [uint32]0
        [void][WinKakao]::GetWindowThreadProcessId($hWnd, [ref]$pidVal)
        if (-not $pids.Contains($pidVal)) { return $true }
        $len = [WinKakao]::GetWindowTextLength($hWnd)
        if ($len -le 0) { return $true }
        $sb = New-Object System.Text.StringBuilder ($len + 2)
        [void][WinKakao]::GetWindowText($hWnd, $sb, $sb.Capacity)
        $title = $sb.ToString().Trim()
        if ($title -eq $target) {
            $script:found = $hWnd
            return $false
        }
        return $true
    }
    $script:found = [IntPtr]::Zero
    [void][WinKakao]::EnumWindows($cb, [IntPtr]::Zero)
    if ($script:found -ne [IntPtr]::Zero) { return $script:found }

    # 부분 일치 보조
    $cb2 = [WinKakao+EnumWindowsProc]{
        param($hWnd, $lParam)
        if (-not [WinKakao]::IsWindowVisible($hWnd)) { return $true }
        $pidVal = [uint32]0
        [void][WinKakao]::GetWindowThreadProcessId($hWnd, [ref]$pidVal)
        if (-not $pids.Contains($pidVal)) { return $true }
        $len = [WinKakao]::GetWindowTextLength($hWnd)
        if ($len -le 0) { return $true }
        $sb = New-Object System.Text.StringBuilder ($len + 2)
        [void][WinKakao]::GetWindowText($hWnd, $sb, $sb.Capacity)
        $title = $sb.ToString().Trim()
        if ($title -and $title -ne "카카오톡" -and $title -ne "KakaoTalk" -and $title.Contains($target)) {
            $script:found = $hWnd
            return $false
        }
        return $true
    }
    [void][WinKakao]::EnumWindows($cb2, [IntPtr]::Zero)
    return $script:found
}

function Focus-RoomInput([IntPtr]$hWnd) {
    if ([WinKakao]::IsIconic($hWnd)) {
        [void][WinKakao]::ShowWindow($hWnd, 9) # SW_RESTORE
        Start-Sleep -Milliseconds 180
    }
    $fg = [WinKakao]::GetForegroundWindow()
    $dummyPid = [uint32]0
    $fgTid = [WinKakao]::GetWindowThreadProcessId($fg, [ref]$dummyPid)
    $curTid = [WinKakao]::GetCurrentThreadId()
    $attached = $false
    if ($fgTid -ne 0 -and $fgTid -ne $curTid) {
        $attached = [WinKakao]::AttachThreadInput($curTid, $fgTid, $true)
    }
    try {
        [void][WinKakao]::SetForegroundWindow($hWnd)
    } finally {
        if ($attached) {
            [void][WinKakao]::AttachThreadInput($curTid, $fgTid, $false)
        }
    }
    Start-Sleep -Milliseconds 150
    $rect = New-Object WinKakao+RECT
    if ([WinKakao]::GetWindowRect($hWnd, [ref]$rect)) {
        $w = $rect.Right - $rect.Left
        $h = $rect.Bottom - $rect.Top
        if ($w -gt 100 -and $h -gt 120) {
            # 카톡 채팅방 하단 메시지 입력창 중앙 클릭
            $cx = [int]($rect.Left + ($w * 0.45))
            $cy = [int]($rect.Bottom - 65)
            [WinKakao]::ClickAt($cx, $cy)
            Start-Sleep -Milliseconds 100
        }
    }
}

$raw = Get-Content -LiteralPath $PayloadPath -Raw -Encoding UTF8
$cfg = $raw | ConvertFrom-Json
$roomName = [string]$cfg.room
$stopFile = [string]$cfg.stopFile
$items = $cfg.items

if (-not $roomName) {
    Start-Sleep -Milliseconds 2100
    $fg = [WinKakao]::GetForegroundWindow()
    $pids = Get-KakaoPids
    $fgPid = [uint32]0
    [void][WinKakao]::GetWindowThreadProcessId($fg, [ref]$fgPid)
    if ($pids.Contains($fgPid)) {
        $len = [WinKakao]::GetWindowTextLength($fg)
        if ($len -gt 0) {
            $sb = New-Object System.Text.StringBuilder ($len + 2)
            [void][WinKakao]::GetWindowText($fg, $sb, $sb.Capacity)
            $t = $sb.ToString().Trim()
            if ($t -and $t -ne "카카오톡" -and $t -ne "KakaoTalk") {
                $roomName = $t
                $targetHwnd = $fg
            }
        }
    }
} else {
    $targetHwnd = Find-RoomHwnd $roomName
}

if (-not $targetHwnd -or $targetHwnd -eq [IntPtr]::Zero) {
    Emit-Json @{ state = "error"; message = "카카오톡에서 '$roomName' 채팅방을 찾지 못했습니다. 방이 열려 있는지 확인해 주세요." }
    exit 1
}

$sentText = 0
$sentImages = 0
$total = @($items).Count

for ($i = 0; $i -lt $total; $i++) {
    if ($stopFile -and (Test-Path -LiteralPath $stopFile)) {
        Emit-Json @{ state = "stopped"; message = "사용자 요청으로 중단했습니다."; sentText = $sentText; sentImages = $sentImages }
        exit 0
    }
    $it = $items[$i]
    $num = [int]$it.number
    Focus-RoomInput $targetHwnd

    if ($it.PSObject.Properties["text"] -and $it.text) {
        $txt = [string]$it.text
        [System.Windows.Forms.Clipboard]::SetText($txt)
        Start-Sleep -Milliseconds 90
        [WinKakao]::SendCtrlV()
        Start-Sleep -Milliseconds 180
        [WinKakao]::SendEnter()
        $sentText++
        Emit-Json @{ state = "sending"; item = $num; sentText = $sentText; sentImages = $sentImages; message = "$($i+1)/$total · ${num}번 문구 전송" }
        Start-Sleep -Milliseconds 450
    } elseif ($it.PSObject.Properties["paths"] -and $it.paths) {
        $col = New-Object System.Collections.Specialized.StringCollection
        $cnt = 0
        foreach ($p in $it.paths) {
            if (Test-Path -LiteralPath $p) {
                [void]$col.Add([string]$p)
                $cnt++
            }
        }
        if ($cnt -eq 0) { continue }
        [System.Windows.Forms.Clipboard]::SetFileDropList($col)
        Start-Sleep -Milliseconds 120
        [WinKakao]::SendCtrlV()
        # 사진 전송 확인 팝업이 뜰 때까지 충분히 대기 후 Enter 한 번으로 전송
        Start-Sleep -Milliseconds 850
        [WinKakao]::SendEnter()
        $sentImages += $cnt
        Emit-Json @{ state = "sending"; item = $num; sentText = $sentText; sentImages = $sentImages; message = "$($i+1)/$total · ${num}번째 사진(${cnt}장) 전송" }
        Start-Sleep -Milliseconds 900
    }
}

Emit-Json @{ state = "done"; sentText = $sentText; sentImages = $sentImages; message = "문구 ${sentText}건 · 사진 ${sentImages}장 전송 완료" }
exit 0
