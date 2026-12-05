# capture_screenshot.ps1 — 表計算作成AI（SpreadsheetAI.exe）のメイン画面を
# 1920x1080 で撮影するスクリプト。GitHub Actions の windows-latest ランナー上で、
# ビルド済み exe を起動して撮影します（Microsoft Store 提出用スクリーンショット）。
#
# 手順:
#   1. 対応している画面モードを列挙し、1920x1080（無ければそれ以上の大きさ）が
#      あれば ChangeDisplaySettingsEx で切り替え、戻り値と切り替え後の
#      解像度を必ず確認する（効かなくても次へ進む）
#   2. exe を起動し、メインウィンドウを探す
#      （PyInstaller の onefile 形式では、窓は子プロセス側に出ます）
#   3. SetWindowPos / MoveWindow でウィンドウを目標サイズへ強制リサイズし、
#      GetWindowRect で実サイズを確認する（目標に届くまで数回試す）。
#      アプリ側は最大サイズを 2560x1440 まで広げてあるため、画面より大きな
#      ウィンドウでも画面サイズに丸められずに済む。1600x950 でも届かなければ
#      エラーにして止める（小さい画像を成功としない）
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
  public static extern bool SetProcessDPIAware();
  [DllImport("user32.dll")]
  public static extern bool SetWindowPos(IntPtr hWnd, IntPtr hWndInsertAfter, int X, int Y, int cx, int cy, uint uFlags);
  [DllImport("user32.dll")]
  public static extern bool MoveWindow(IntPtr hWnd, int X, int Y, int nWidth, int nHeight, bool bRepaint);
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

# DPI の仮想化で座標がずれないよう、プロセスを DPI 対応にする（ベストエフォート）
try { [Native]::SetProcessDPIAware() | Out-Null } catch {}

function Get-ScreenSize {
  $dm = New-Object Native+DEVMODE
  $dm.dmSize = 156  # sizeof(DEVMODEA)
  if ([Native]::EnumDisplaySettings($null, -1, [ref]$dm)) {
    return @($dm.dmPelsWidth, $dm.dmPelsHeight)
  }
  return @(0, 0)
}

function Set-ScreenResolution([int]$W, [int]$H) {
  # 対応モードを列挙し、希望ちょうどのモード（無ければ希望以上で最小の物）を選ぶ
  $exact = $null
  $fit = $null
  for ($i = 0; ; $i++) {
    $m = New-Object Native+DEVMODE
    $m.dmSize = 156
    if (-not [Native]::EnumDisplaySettings($null, $i, [ref]$m)) { break }
    if ($m.dmPelsWidth -eq $W -and $m.dmPelsHeight -eq $H) {
      if ($null -eq $exact -or $m.dmBitsPerPel -gt $exact.dmBitsPerPel) { $exact = $m }
    } elseif ($m.dmPelsWidth -ge $W -and $m.dmPelsHeight -ge $H) {
      if ($null -eq $fit -or
          ($m.dmPelsWidth * $m.dmPelsHeight) -lt ($fit.dmPelsWidth * $fit.dmPelsHeight)) { $fit = $m }
    }
  }
  $mode = $exact
  if ($null -eq $mode) { $mode = $fit }
  if ($null -eq $mode) {
    Write-Host "no supported display mode >= ${W}x${H}; keeping the current resolution"
    return $false
  }
  # DM_PELSWIDTH | DM_PELSHEIGHT | DM_BITSPERPEL | DM_DISPLAYFREQUENCY
  $mode.dmFields = 0x80000 -bor 0x100000 -bor 0x40000 -bor 0x400000
  # CDS_UPDATEREGISTRY = 1
  $rc = [Native]::ChangeDisplaySettingsEx($null, [ref]$mode, [IntPtr]::Zero, 1, [IntPtr]::Zero)
  Write-Host "ChangeDisplaySettingsEx($($mode.dmPelsWidth)x$($mode.dmPelsHeight)) -> $rc (0 = DISP_CHANGE_SUCCESSFUL)"
  if ($rc -ne 0) { return $false }
  Start-Sleep -Seconds 2
  $now = Get-ScreenSize
  Write-Host "screen now: $($now[0])x$($now[1])"
  return ($now[0] -ge $W -and $now[1] -ge $H)
}

function Set-WindowSize([IntPtr]$Hwnd, [int]$W, [int]$H) {
  # 通常表示に戻し、SetWindowPos と MoveWindow の両方で目標サイズを試し、
  # その都度 GetWindowRect で実サイズを確認する
  [Native]::ShowWindow($Hwnd, 9) | Out-Null  # SW_RESTORE
  $r = New-Object Native+RECT
  $cw = 0; $ch = 0
  for ($i = 0; $i -lt 5; $i++) {
    [Native]::SetWindowPos($Hwnd, [IntPtr]::Zero, 0, 0, $W, $H, 0x0040) | Out-Null  # SWP_SHOWWINDOW
    Start-Sleep -Milliseconds 700
    [Native]::GetWindowRect($Hwnd, [ref]$r) | Out-Null
    $cw = $r.Right - $r.Left; $ch = $r.Bottom - $r.Top
    Write-Host "resize try $($i + 1) SetWindowPos ${W}x${H}: got ${cw}x${ch}"
    if ($cw -ge $W -and $ch -ge $H) { return @($cw, $ch) }
    [Native]::MoveWindow($Hwnd, 0, 0, $W, $H, $true) | Out-Null
    Start-Sleep -Milliseconds 700
    [Native]::GetWindowRect($Hwnd, [ref]$r) | Out-Null
    $cw = $r.Right - $r.Left; $ch = $r.Bottom - $r.Top
    Write-Host "resize try $($i + 1) MoveWindow ${W}x${H}: got ${cw}x${ch}"
    if ($cw -ge $W -and $ch -ge $H) { return @($cw, $ch) }
  }
  return @($cw, $ch)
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

# --- 1. 画面解像度を目標まで上げる（確認つき・ベストエフォート） ---
$before = Get-ScreenSize
Write-Host "screen before: $($before[0])x$($before[1])"
if ($before[0] -lt $TargetW -or $before[1] -lt $TargetH) {
  $null = Set-ScreenResolution $TargetW $TargetH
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

# --- 3. ウィンドウを目標サイズへ強制リサイズし、実サイズを確認する ---
$size = Set-WindowSize $hwnd $TargetW $TargetH
$w = $size[0]; $h = $size[1]
Write-Host "window size: ${w}x${h}"
if ($w -lt 1366 -or $h -lt 768) {
  # 目標が無理なら、画面に収まる大きめのサイズ（1600x950）でもう一度試す
  $size = Set-WindowSize $hwnd 1600 950
  $w = $size[0]; $h = $size[1]
  Write-Host "window size (retry 1600x950): ${w}x${h}"
}
if ($w -lt 1366 -or $h -lt 768) {
  throw "window could not be enlarged to at least 1366x768 (got ${w}x${h})"
}
[Native]::SetForegroundWindow($hwnd) | Out-Null
Start-Sleep -Seconds 2

$rect = New-Object Native+RECT
[Native]::GetWindowRect($hwnd, [ref]$rect) | Out-Null
$w = $rect.Right - $rect.Left
$h = $rect.Bottom - $rect.Top
Write-Host "final window size: ${w}x${h}"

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
  $size2 = New-Object System.Drawing.Size($w, $h)
  $gfx.CopyFromScreen($rect.Left, $rect.Top, 0, 0, $size2)
  $gfx.Dispose()
}

$fullOut = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutPath)
$bmp.Save($fullOut, [System.Drawing.Imaging.ImageFormat]::Png)
Write-Host "saved: $fullOut ($($bmp.Width)x$($bmp.Height))"
$bmp.Dispose()

# --- 後片付け ---
Get-Process -Name "SpreadsheetAI" -ErrorAction SilentlyContinue |
  Stop-Process -Force -ErrorAction SilentlyContinue
