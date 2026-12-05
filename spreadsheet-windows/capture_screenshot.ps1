# capture_screenshot.ps1 — 表計算作成AI（SpreadsheetAI.exe）のメイン画面を
# 1920x1080 で撮影するスクリプト。GitHub Actions の windows-latest ランナー上で、
# ビルド済み exe を起動して撮影します（Microsoft Store 提出用スクリーンショット）。
#
# 手順:
#   1. 画面解像度を 1920x1080 へ上げる（できなければそのまま進む）
#   2. exe を起動し、メインウィンドウを探す
#      （PyInstaller の onefile 形式では、窓は子プロセス側に出ます）
#   3. ウィンドウを 1920x1080 に広げて前面に出す
#   4. PrintWindow でウィンドウ全体を描画して PNG 保存
#      （単調な絵になった場合は CopyFromScreen で撮り直す）
# 撮影対象はアプリのウィンドウだけです。デスクトップ全体は撮りません。
#
# 使い方: pwsh -File capture_screenshot.ps1 [-ExePath <path>] [-OutPath <path>]

param(
  [string]$ExePath = ".\dist\SpreadsheetAI.exe",
  [string]$OutPath = ".\screen-main-1920x1080.png",
  [int]$TargetW = 1920,
  [int]$TargetH = 1080
)

$ErrorActionPreference = "Stop"

Add-Type -AssemblyName System.Drawing

$native = @"
using System;
using System.Runtime.InteropServices;
public static class Native {
  [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Ansi)]
  public struct DEVMODE {
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)] public string dmDeviceName;
    public short dmSpecVersion;
    public short dmDriverVersion;
    public short dmSize;
    public short dmDriverExtra;
    public int dmFields;
    public int dmPositionX;
    public int dmPositionY;
    public int dmDisplayOrientation;
    public int dmDisplayFixedOutput;
    public short dmColor;
    public short dmDuplex;
    public short dmYResolution;
    public short dmTTOption;
    public short dmCollate;
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)] public string dmFormName;
    public short dmLogPixels;
    public int dmBitsPerPel;
    public int dmPelsWidth;
    public int dmPelsHeight;
    public int dmDisplayFlags;
    public int dmDisplayFrequency;
  }
  [DllImport("user32.dll", CharSet = CharSet.Ansi)]
  public static extern bool EnumDisplaySettings(string deviceName, int modeNum, ref DEVMODE devMode);
  [DllImport("user32.dll", CharSet = CharSet.Ansi)]
  public static extern int ChangeDisplaySettingsEx(string deviceName, ref DEVMODE devMode, IntPtr hwnd, int flags, IntPtr lParam);
  [DllImport("user32.dll")]
  public static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int X, int Y, int cx, int cy, uint uFlags);
  [DllImport("user32.dll")]
  public static extern bool GetWindowRect(IntPtr hWnd, out RECT lpRect);
  [DllImport("user32.dll")]
  public static extern bool PrintWindow(IntPtr hWnd, IntPtr hdcBlt, uint nFlags);
  [DllImport("user32.dll")]
  public static extern bool SetForegroundWindow(IntPtr hWnd);
  [DllImport("user32.dll")]
  public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
  public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
}
"@
Add-Type -TypeDefinition $native

function Get-ScreenSize {
  $dm = New-Object Native+DEVMODE
  $dm.dmSize = 156  # sizeof(DEVMODEA)
  if ([Native]::EnumDisplaySettings($null, -1, [ref]$dm)) {
    return @($dm.dmPelsWidth, $dm.dmPelsHeight)
  }
  return @(0, 0)
}

function Test-BitmapNotBlank($bitmap) {
  # 格子状に画素を拾い、色の種類が少なすぎる（真っ白・真っ黒）絵でないか確かめる
  $colors = @{}
  for ($x = 0; $x -lt $bitmap.Width; $x += 61) {
    for ($y = 0; $y -lt $bitmap.Height; $y += 61) {
      $c = $bitmap.GetPixel($x, $y)
      $colors["$($c.R),$($c.G),$($c.B)"] = $true
    }
  }
  return $colors.Count -gt 12
}

# --- 1. 画面解像度を 1920x1080 へ上げる（ベストエフォート） ---
$before = Get-ScreenSize
Write-Host "screen before: $($before[0])x$($before[1])"
if ($before[0] -lt $TargetW -or $before[1] -lt $TargetH) {
  $dm = New-Object Native+DEVMODE
  $dm.dmSize = 156
  [Native]::EnumDisplaySettings($null, -1, [ref]$dm) | Out-Null
  $dm.dmPelsWidth = $TargetW
  $dm.dmPelsHeight = $TargetH
  $dm.dmFields = 0x80000 -bor 0x100000  # DM_PELSWIDTH | DM_PELSHEIGHT
  $rc = [Native]::ChangeDisplaySettingsEx($null, [ref]$dm, [IntPtr]::Zero, 0, [IntPtr]::Zero)
  Write-Host "ChangeDisplaySettingsEx -> $rc (0 = success)"
  Start-Sleep -Seconds 2
  $after = Get-ScreenSize
  Write-Host "screen after: $($after[0])x$($after[1])"
}

# --- 2. exe を起動し、メインウィンドウを探す ---
$exeFull = (Resolve-Path $ExePath).Path
$proc = Start-Process -FilePath $exeFull -PassThru
Write-Host "launched pid $($proc.Id): $exeFull"
$hwnd = [IntPtr]::Zero
$title = ""
for ($i = 0; $i -lt 90; $i++) {
  Start-Sleep -Seconds 1
  foreach ($p in (Get-Process -Name "SpreadsheetAI" -ErrorAction SilentlyContinue)) {
    try { $p.Refresh() } catch {}
    if ($p.MainWindowHandle -ne [IntPtr]::Zero) {
      $hwnd = $p.MainWindowHandle
      $title = $p.MainWindowTitle
      break
    }
  }
  if ($hwnd -ne [IntPtr]::Zero) { break }
}
if ($hwnd -eq [IntPtr]::Zero) { throw "SpreadsheetAI main window not found" }
Write-Host "window title: $title"

# --- 3. ウィンドウを 1920x1080 に広げて前面へ ---
[Native]::ShowWindow($hwnd, 9) | Out-Null  # SW_RESTORE
[Native]::SetWindowPos($hwnd, [IntPtr]::Zero, 0, 0, $TargetW, $TargetH, 0x0040) | Out-Null  # SWP_SHOWWINDOW
[Native]::SetForegroundWindow($hwnd) | Out-Null
Start-Sleep -Seconds 3

$rect = New-Object Native+RECT
[Native]::GetWindowRect($hwnd, [ref]$rect) | Out-Null
$w = $rect.Right - $rect.Left
$h = $rect.Bottom - $rect.Top
Write-Host "window size: ${w}x${h}"

# --- 4. PrintWindow でウィンドウ全体を描画 ---
$bmp = New-Object System.Drawing.Bitmap($w, $h)
$gfx = [System.Drawing.Graphics]::FromImage($bmp)
$hdc = $gfx.GetHdc()
$okPrint = [Native]::PrintWindow($hwnd, $hdc, 2)  # PW_RENDERFULLCONTENT
$gfx.ReleaseHdc($hdc)
$gfx.Dispose()
Write-Host "PrintWindow: $okPrint"

# --- 5. 単調な絵なら CopyFromScreen で撮り直す ---
if (-not (Test-BitmapNotBlank $bmp)) {
  Write-Host "PrintWindow result looks blank; retrying with CopyFromScreen"
  $bmp.Dispose()
  $bmp = New-Object System.Drawing.Bitmap($w, $h)
  $gfx = [System.Drawing.Graphics]::FromImage($bmp)
  $size = New-Object System.Drawing.Size($w, $h)
  $gfx.CopyFromScreen($rect.Left, $rect.Top, 0, 0, $size)
  $gfx.Dispose()
}

$fullOut = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutPath)
$bmp.Save($fullOut, [System.Drawing.Imaging.ImageFormat]::Png)
Write-Host "saved: $fullOut ($($bmp.Width)x$($bmp.Height))"
$bmp.Dispose()

# --- 後片付け ---
Get-Process -Name "SpreadsheetAI" -ErrorAction SilentlyContinue |
  Stop-Process -Force -ErrorAction SilentlyContinue
