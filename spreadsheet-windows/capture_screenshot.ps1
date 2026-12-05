# capture_screenshot.ps1 — 表計算作成AI（SpreadsheetAI.exe）のメイン画面を
# 1920x1080 で撮影するスクリプト。GitHub Actions の windows-latest ランナー上で、
# ビルド済み exe を起動して撮影します（Microsoft Store 提出用スクリーンショット）。
#
# 手順:
#   1. 画面解像度の切り替えを試す（ベストエフォート）。ただし切り替えの
#      確認は EnumDisplaySettings ではなく GetSystemMetrics
#      （実際の画面の大きさ）で行う
#   2. exe を --shot-size 付きで起動し、メインウィンドウを探す
#      （PyInstaller の onefile 形式では、窓は子プロセス側に出ます）。
#      アプリは最初から目標サイズで窓を組み立てるため、外からの
#      リサイズに頼らずに済む。目標サイズになっていなければ、
#      SetWindowPos / MoveWindow の強制リサイズを予備として試す
#   3. PrintWindow でウィンドウ全体を描画して PNG 保存する。
#      PrintWindow は実際の画面の大きさに関係なく窓の全面を描ける
#      （画面より大きな窓でも全体が撮れる）。単調な絵になった場合は
#      フラグを変えてもう一度 PrintWindow を試し、それでも駄目で、
#      かつ窓が実際の画面に収まる場合だけ CopyFromScreen で撮り直す。
#      どの方法でも撮れなければ、悪い画像を成功とせずエラーで止める
# 撮影対象はアプリのウィンドウだけです。デスクトップ全体は撮りません。
#
# 第2回の撮影で分かった事（原因の記録）:
#   - ランナーの仮想ディスプレイでは、ChangeDisplaySettingsEx が成功を
#     返し EnumDisplaySettings が 1920x1080 を示しても、実際の画面は
#     1024x768 のままだった（撮れた絵の実物が、タスクバーごと
#     1024x768 の範囲にだけあり、外側は真っ黒だった事で確認）。
#     そのため確認は GetSystemMetrics で行う形に変えた。
#   - 外からのリサイズ自体は窓に効いていた（GetWindowRect は
#     1920x1080 を示した）が、窓が実際の画面より大きいため、見えるのは
#     左上の 1024x768 分だけで、下の段（出力・結果・ボタン）は
#     画面の外にはみ出していた。
#   - PrintWindow の絵は「単調」判定で捨てられ、CopyFromScreen が
#     1920x1080 の範囲を 1024x768 の画面から写したため、外側が
#     真っ黒な絵が成果物になった。単調判定も粗かった（61px 間隔・
#     色の種類だけ）ため、判定方法も細かくした。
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
  [DllImport("user32.dll")]
  public static extern int GetSystemMetrics(int nIndex);
  [DllImport("user32.dll")]
  public static extern bool RedrawWindow(IntPtr hWnd, IntPtr lprcUpdate, IntPtr hrgnUpdate, uint flags);
  public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
}
"@
Add-Type -TypeDefinition $native

# DPI の仮想化で座標がずれないよう、プロセスを DPI 対応にする（ベストエフォート）
try { [Native]::SetProcessDPIAware() | Out-Null } catch {}

function Get-ScreenSize {
  # 実際の画面の大きさ（ピクセル）を返す。EnumDisplaySettings は
  # 「設定したつもりの値」を返す事があるため（第2回の撮影で確認）、
  # GetSystemMetrics で実際のデスクトップの大きさを取る。
  $w = [Native]::GetSystemMetrics(0)  # SM_CXSCREEN
  $h = [Native]::GetSystemMetrics(1)  # SM_CYSCREEN
  return @($w, $h)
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
  # 細かめの格子で画素を拾い、色の種類と真っ黒の割合から
  # 「真っ白・真っ黒な失敗絵」でないか確かめる。このアプリの画面は
  # 白っぽい部分が多いため、色の種類だけで判定すると正常な絵を
  # 捨ててしまう（第2回の撮影で発生）。真っ黒の割合も併せて見る。
  $colors = @{}
  $total = 0
  $black = 0
  for ($x = 0; $x -lt $bitmap.Width; $x += 25) {
    for ($y = 0; $y -lt $bitmap.Height; $y += 25) {
      $c = $bitmap.GetPixel($x, $y)
      $colors["$($c.R),$($c.G),$($c.B)"] = $true
      $total++
      if ($c.R -lt 8 -and $c.G -lt 8 -and $c.B -lt 8) { $black++ }
    }
  }
  if ($total -eq 0) { return $false }
  $blackRatio = $black / $total
  Write-Host "blank check: colors=$($colors.Count) blackRatio=$([math]::Round($blackRatio, 3))"
  return ($colors.Count -gt 8 -and $blackRatio -lt 0.98)
}

function Capture-PrintWindow([IntPtr]$Hwnd, [int]$W, [int]$H, [int]$Flags) {
  # PrintWindow で窓の全面を描いて取り出す（画面より大きな窓でも全体が撮れる）
  $bmp = New-Object System.Drawing.Bitmap($W, $H)
  $gfx = [System.Drawing.Graphics]::FromImage($bmp)
  $hdc = $gfx.GetHdc()
  $ok = [Native]::PrintWindow($Hwnd, $hdc, $Flags)
  $gfx.ReleaseHdc($hdc)
  $gfx.Dispose()
  Write-Host "PrintWindow(flags=$Flags): $ok"
  return $bmp
}

# --- 1. 画面解像度の切り替えを試す（実際の画面で確認・ベストエフォート） ---
$before = Get-ScreenSize
Write-Host "screen before: $($before[0])x$($before[1])"
if ($before[0] -lt $TargetW -or $before[1] -lt $TargetH) {
  $null = Set-ScreenResolution $TargetW $TargetH
}

# --- 2. exe を起動し、メインウィンドウを探す ---
$exeFull = (Resolve-Path $ExePath).Path
$proc = Start-Process -FilePath $exeFull -ArgumentList "--shot-size", "${TargetW}x${TargetH}" -PassThru
Write-Host "launched pid $($proc.Id): $exeFull --shot-size ${TargetW}x${TargetH}"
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

# --- 3. ウィンドウの大きさを確認する ---
# アプリは --shot-size で指定した大きさで起動しているため、通常は
# 外から触らなくても目標サイズになっている。なっていない場合
# （古い exe 等）だけ、従来の強制リサイズを予備として試す。
$rect = New-Object Native+RECT
[Native]::GetWindowRect($hwnd, [ref]$rect) | Out-Null
$w = $rect.Right - $rect.Left
$h = $rect.Bottom - $rect.Top
Write-Host "window size: ${w}x${h}"
if ($w -lt $TargetW -or $h -lt $TargetH) {
  $size = Set-WindowSize $hwnd $TargetW $TargetH
  $w = $size[0]; $h = $size[1]
  Write-Host "window size (after external resize): ${w}x${h}"
}
if ($w -lt 1366 -or $h -lt 768) {
  # 目標が無理なら、大きめのサイズ（1600x950）でもう一度試す
  $size = Set-WindowSize $hwnd 1600 950
  $w = $size[0]; $h = $size[1]
  Write-Host "window size (retry 1600x950): ${w}x${h}"
}
if ($w -lt 1366 -or $h -lt 768) {
  throw "window could not be enlarged to at least 1366x768 (got ${w}x${h})"
}
[Native]::SetForegroundWindow($hwnd) | Out-Null
Start-Sleep -Seconds 2
# 撮影の前に、窓の再描画を同期的に促しておく
try {
  [Native]::RedrawWindow($hwnd, [IntPtr]::Zero, [IntPtr]::Zero, 0x0181) | Out-Null
} catch {}
Start-Sleep -Milliseconds 500

$rect = New-Object Native+RECT
[Native]::GetWindowRect($hwnd, [ref]$rect) | Out-Null
$w = $rect.Right - $rect.Left
$h = $rect.Bottom - $rect.Top
Write-Host "final window size: ${w}x${h}"

# --- 4. PrintWindow でウィンドウ全体を描画 ---
# PrintWindow は実際の画面の大きさに関係なく、窓の全面を描いて
# 取り出せる（画面より大きな窓でも全体が撮れる）。まず
# PW_RENDERFULLCONTENT で撮り、単調な絵ならフラグなしでもう一度試す。
$bmp = Capture-PrintWindow $hwnd $w $h 2
if (-not (Test-BitmapNotBlank $bmp)) {
  Write-Host "PrintWindow (PW_RENDERFULLCONTENT) looks blank; retrying with flags=0"
  $bmp.Dispose()
  $bmp = Capture-PrintWindow $hwnd $w $h 0
}

# --- 5. それでも単調な絵なら、窓が実際の画面に収まる場合だけ CopyFromScreen ---
# 窓が実際の画面より大きい時に CopyFromScreen を使うと、画面の外側が
# 真っ黒な絵になってしまう（第2回の失敗）。その場合は撮り直さず、
# 下の検査でエラーにして止める。
if (-not (Test-BitmapNotBlank $bmp)) {
  $real = Get-ScreenSize
  $fits = ($rect.Left -ge 0 -and $rect.Top -ge 0 -and
           $rect.Right -le $real[0] -and $rect.Bottom -le $real[1])
  if ($fits) {
    Write-Host "PrintWindow result looks blank; retrying with CopyFromScreen"
    $bmp.Dispose()
    $bmp = New-Object System.Drawing.Bitmap($w, $h)
    $gfx = [System.Drawing.Graphics]::FromImage($bmp)
    $size2 = New-Object System.Drawing.Size($w, $h)
    $gfx.CopyFromScreen($rect.Left, $rect.Top, 0, 0, $size2)
    $gfx.Dispose()
  } else {
    Write-Host "window (${w}x${h}) exceeds the real screen ($($real[0])x$($real[1])); skipping CopyFromScreen"
  }
}
if (-not (Test-BitmapNotBlank $bmp)) {
  throw "captured image looks blank"
}
if ($bmp.Width -lt 1366 -or $bmp.Height -lt 768) {
  throw "captured image too small: $($bmp.Width)x$($bmp.Height)"
}

$fullOut = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutPath)
$bmp.Save($fullOut, [System.Drawing.Imaging.ImageFormat]::Png)
Write-Host "saved: $fullOut ($($bmp.Width)x$($bmp.Height))"
$bmp.Dispose()

# --- 後片付け ---
Get-Process -Name "SpreadsheetAI" -ErrorAction SilentlyContinue |
  Stop-Process -Force -ErrorAction SilentlyContinue
