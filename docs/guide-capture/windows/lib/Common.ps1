# Shared helpers for the Windows guide captures. Dot-source this file:
#   . "$PSScriptRoot\..\lib\Common.ps1"
#
# Windows PowerShell 5.1, no administrator rights needed.

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing, System.Windows.Forms, UIAutomationClient, UIAutomationTypes
if (-not ('FerryCapture.Native' -as [type])) {
    Add-Type -Path (Join-Path $PSScriptRoot 'Native.cs') -ReferencedAssemblies System.Drawing
}
[void][FerryCapture.Native]::MakeDpiAware()

$script:OwnInputTick = [FerryCapture.Native]::LastInputTick()
$script:OwnCursor = $null

function Write-Step([string]$Message) { Write-Host ("[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $Message) }

# ---------------------------------------------------------------- windows

function Get-TopWindows {
    [FerryCapture.Native]::ListWindows() | Where-Object { $_.Visible -and $_.Width -gt 0 }
}

# Wait for a visible top-level window. Match by process name, title (regex) and/or class.
function Wait-ForWindow {
    param([string]$Process, [string]$Title, [string]$Class, [int]$ProcessId = 0,
          [int]$TimeoutSec = 30, [switch]$Optional)
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    do {
        $pidSet = $null
        if ($Process) { $pidSet = @(Get-Process -Name $Process -ErrorAction SilentlyContinue | ForEach-Object { $_.Id }) }
        foreach ($w in (Get-TopWindows)) {
            if ($ProcessId -and $w.ProcessId -ne $ProcessId) { continue }
            if ($pidSet -ne $null -and ($pidSet -notcontains [int]$w.ProcessId)) { continue }
            if ($Title -and $w.Title -notmatch $Title) { continue }
            if ($Class -and $w.ClassName -ne $Class) { continue }
            if (-not $w.Title -and -not $Class) { continue }
            return $w
        }
        Start-Sleep -Milliseconds 300
    } while ((Get-Date) -lt $deadline)
    if ($Optional) { return $null }
    throw "Timed out waiting for a window (process=$Process title=$Title class=$Class)"
}

function Set-WindowFront($Window) { [FerryCapture.Native]::Focus($Window.Handle); Start-Sleep -Milliseconds 400 }
function Set-WindowBounds($Window, [int]$X, [int]$Y, [int]$W, [int]$H) {
    [FerryCapture.Native]::Move($Window.Handle, $X, $Y, $W, $H); Start-Sleep -Milliseconds 400
}
function Close-Window($Window) { [FerryCapture.Native]::CloseWindow($Window.Handle) }

# Current frame of a window handle (fresh numbers, windows move).
function Get-WindowFrame($Window) {
    $r = New-Object FerryCapture.RECT
    [void][FerryCapture.Native]::GetFrameRect([IntPtr]$Window.Handle, [ref]$r)
    [pscustomobject]@{ X = $r.Left; Y = $r.Top; Width = $r.Right - $r.Left; Height = $r.Bottom - $r.Top }
}

# ---------------------------------------------------------------- capture

function Save-Bitmap($Bitmap, [string]$Path) {
    New-Item -ItemType Directory -Force -Path (Split-Path $Path) | Out-Null
    $Bitmap.Save($Path, [System.Drawing.Imaging.ImageFormat]::Png); $Bitmap.Dispose()
    Write-Step "saved $Path"
}

# One window, exactly: its visible frame (DWM extended frame bounds), raised first.
# -Print uses PrintWindow instead (works when covered, but some apps draw black).
function Save-WindowShot($Window, [string]$Path, [switch]$Print, [int]$Pad = 0) {
    Assert-NoUserInput
    if ($Print) { Save-Bitmap ([FerryCapture.Native]::CaptureWindowPrint($Window.Handle)) $Path; return }
    Set-WindowFront $Window
    Save-Bitmap ([FerryCapture.Native]::CaptureWindowFromScreen($Window.Handle, $Pad)) $Path
}

function Save-RegionShot([int]$X, [int]$Y, [int]$W, [int]$H, [string]$Path) {
    Assert-NoUserInput
    Save-Bitmap ([FerryCapture.Native]::CaptureRect($X, $Y, $W, $H)) $Path
}

# ---------------------------------------------------------------- input

function Get-Scale {
    $g = [System.Drawing.Graphics]::FromHwnd([IntPtr]::Zero)
    try { $g.DpiX / 96.0 } finally { $g.Dispose() }
}

function Save-OwnInput {
    $script:OwnInputTick = [FerryCapture.Native]::LastInputTick()
    $x = 0; $y = 0; [FerryCapture.Native]::CursorPos([ref]$x, [ref]$y)
    $script:OwnCursor = @($x, $y)
}

# If the last input event is not one of ours, or the pointer is not where we left it,
# somebody else is using the computer: stop instead of fighting over the pointer.
function Assert-NoUserInput {
    if ($env:FERRY_CAPTURE_NO_GUARD) { return }
    $tick = [FerryCapture.Native]::LastInputTick()
    $x = 0; $y = 0; [FerryCapture.Native]::CursorPos([ref]$x, [ref]$y)
    $moved = $script:OwnCursor -and ([math]::Abs($x - $script:OwnCursor[0]) -gt 3 -or [math]::Abs($y - $script:OwnCursor[1]) -gt 3)
    if ($tick -ne $script:OwnInputTick -or $moved) {
        throw 'UserInputDetected: the mouse or keyboard was used during the run'
    }
}

# Move the pointer in small steps so a recording shows it travelling.
function Move-Pointer([int]$X, [int]$Y, [int]$Steps = 25, [int]$StepMs = 12) {
    $x0 = 0; $y0 = 0; [FerryCapture.Native]::CursorPos([ref]$x0, [ref]$y0)
    for ($i = 1; $i -le $Steps; $i++) {
        $t = $i / $Steps; $t = $t * $t * (3 - 2 * $t)        # ease in and out
        [FerryCapture.Native]::SetCursor([int]($x0 + ($X - $x0) * $t), [int]($y0 + ($Y - $y0) * $t))
        Start-Sleep -Milliseconds $StepMs
    }
    Save-OwnInput
}

function Click-At([int]$X, [int]$Y, [switch]$Double) {
    Assert-NoUserInput
    Move-Pointer $X $Y
    foreach ($n in 1..$(if ($Double) { 2 } else { 1 })) {
        [FerryCapture.Native]::MouseButton($true, $true); Start-Sleep -Milliseconds 40
        [FerryCapture.Native]::MouseButton($true, $false); Start-Sleep -Milliseconds 90
    }
    Save-OwnInput
}

function Send-Text([string]$Text) {
    Assert-NoUserInput
    foreach ($c in $Text.ToCharArray()) { [FerryCapture.Native]::UnicodeChar($c); Start-Sleep -Milliseconds 25 }
    Save-OwnInput
}

# Virtual-key codes: ENTER 0x0D, TAB 0x09, ESC 0x1B, LWIN 0x5B, CTRL 0x11, ALT 0x12, SPACE 0x20, A 0x41, L 0x4C
function Send-Key([int[]]$Keys) {
    Assert-NoUserInput
    foreach ($k in $Keys) { [FerryCapture.Native]::Key([uint16]$k, $true); Start-Sleep -Milliseconds 30 }
    $rev = @($Keys); [array]::Reverse($rev)
    foreach ($k in $rev) { [FerryCapture.Native]::Key([uint16]$k, $false); Start-Sleep -Milliseconds 30 }
    Save-OwnInput
}

# ---------------------------------------------------------------- UI Automation

$script:UIA = [System.Windows.Automation.AutomationElement]

function Get-UiaRoot($Window) { $script:UIA::FromHandle([IntPtr]$Window.Handle) }

# Find a control under $Root by name (exact or regex), automation id and/or control type name.
function Find-Control {
    param($Root, [string]$Name, [string]$NameLike, [string]$AutomationId, [string]$Type, [int]$TimeoutSec = 10)
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    do {
        $all = $Root.FindAll([System.Windows.Automation.TreeScope]::Descendants,
                             [System.Windows.Automation.Condition]::TrueCondition)
        foreach ($e in $all) {
            $c = $e.Current
            if ($Name -and $c.Name -ne $Name) { continue }
            if ($NameLike -and $c.Name -notmatch $NameLike) { continue }
            if ($AutomationId -and $c.AutomationId -ne $AutomationId) { continue }
            if ($Type -and $c.ControlType.ProgrammaticName -ne "ControlType.$Type") { continue }
            if ($c.IsOffscreen) { continue }
            return $e
        }
        Start-Sleep -Milliseconds 400
    } while ((Get-Date) -lt $deadline)
    return $null
}

function Get-ControlRect($El) {
    $r = $El.Current.BoundingRectangle
    [pscustomobject]@{ X = [int]$r.X; Y = [int]$r.Y; Width = [int]$r.Width; Height = [int]$r.Height }
}

# Invoke a control: InvokePattern, or Toggle/SelectionItem/ExpandCollapse, else a real click at its centre.
# -Visible always uses the pointer so a recording shows it.
function Invoke-Control($El, [switch]$Visible) {
    Assert-NoUserInput
    if (-not $Visible) {
        foreach ($p in @([System.Windows.Automation.InvokePattern]::Pattern, [System.Windows.Automation.SelectionItemPattern]::Pattern)) {
            $obj = $null
            if ($El.TryGetCurrentPattern($p, [ref]$obj)) {
                if ($obj -is [System.Windows.Automation.InvokePattern]) { $obj.Invoke() } else { $obj.Select() }
                return 'pattern'
            }
        }
    }
    $r = Get-ControlRect $El
    Click-At ($r.X + [int]($r.Width / 2)) ($r.Y + [int]($r.Height / 2))
    return 'click'
}

# Set a text value with ValuePattern; falls back to clicking and typing.
function Set-ControlText($El, [string]$Text) {
    $obj = $null
    if ($El.TryGetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern, [ref]$obj) -and -not $obj.Current.IsReadOnly) {
        $obj.SetValue($Text); return 'pattern'
    }
    $r = Get-ControlRect $El
    Click-At ($r.X + [int]($r.Width / 2)) ($r.Y + [int]($r.Height / 2))
    Send-Key @(0x11, 0x41); Send-Text $Text
    return 'typed'
}

# Dump a window's controls (name, type, id, rect): used to find what to click.
function Show-Controls($Root) {
    foreach ($e in $Root.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)) {
        $c = $e.Current
        '{0,-18} {1,-14} {2,-30} {3}' -f $c.ControlType.ProgrammaticName.Replace('ControlType.', ''), $c.AutomationId, $c.Name, $c.BoundingRectangle
    }
}

# ---------------------------------------------------------------- misc

function New-WorkDir([string]$Name) {
    $d = Join-Path $env:TEMP "ferry-capture\$Name"
    New-Item -ItemType Directory -Force -Path $d | Out-Null
    $d
}

function Stop-OwnProcess($Proc) {
    if ($Proc -and -not $Proc.HasExited) { try { Stop-Process -Id $Proc.Id -Force } catch { } }
}

# Windows Security "Check apps and files" (SmartScreen for apps): 'On', 'Warn', 'Off' or 'Unknown'. Read only.
function Get-SmartScreenState {
    $v = $null
    try { $v = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer' -Name SmartScreenEnabled -ErrorAction Stop).SmartScreenEnabled } catch { }
    $pol = $null
    try { $pol = (Get-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\System' -Name EnableSmartScreen -ErrorAction Stop).EnableSmartScreen } catch { }
    if ($pol -eq 0) { return 'Off' }
    switch ($v) { 'Off' { 'Off' } 'Warn' { 'Warn' } 'RequireAdmin' { 'On' } $null { 'Unknown' } default { $v } }
}

# Side file next to a raw shot: where to draw rings, what to blur (image pixels), what to crop.
function Save-ShotMeta([string]$RawDir, [string]$Name, [hashtable]$Meta) {
    $Meta.file = $Name
    New-Item -ItemType Directory -Force -Path $RawDir | Out-Null
    ConvertTo-Json -InputObject $Meta -Depth 5 -Compress | Set-Content (Join-Path $RawDir "$Name.json") -Encoding UTF8
}

# Rectangle of $El relative to the captured picture origin ($Frame is the capture's X, Y).
function Get-RelativeRect($El, $Frame) {
    $r = Get-ControlRect $El
    @(($r.X - $Frame.X), ($r.Y - $Frame.Y), $r.Width, $r.Height)
}

# The foreground window, as an object like Get-TopWindows returns (null if none).
function Get-ForegroundWin { [FerryCapture.Native]::Foreground() }

# Wait until the foreground window matches (Title regex / Class); never types into the wrong place.
function Wait-ForegroundWin([string]$Title, [string]$Class, [int]$TimeoutSec = 10) {
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    do {
        $f = Get-ForegroundWin
        if ($f -and (-not $Title -or $f.Title -match $Title) -and (-not $Class -or $f.ClassName -eq $Class)) { return $f }
        Start-Sleep -Milliseconds 250
    } while ((Get-Date) -lt $deadline)
    $null
}
