# win-02 .. win-05 and the clip "win-smartscreen": start the downloaded installer the way a
# person does (through Explorer, so Windows applies the Mark of the Web), show whatever
# warning Windows raises, click through Ferry Setup, and finish WITHOUT starting Ferry.
#
# Windows can answer in three ways, and this script handles each by what it sees:
#   - the blue "Windows protected your PC" box (SmartScreen): win-02, win-03 and the clip;
#   - the older "Open File - Security Warning" box: saved as win-security-warning;
#   - nothing: the setup window opens straight away.
# Ferry stays installed afterwards for the next shots; uninstall.ps1 removes it.
param(
    [string]$RawDir = (Join-Path $env:TEMP 'ferry-capture\raw'),
    [string]$Installer = (Join-Path $env:TEMP 'ferry-capture\win-01\dl\Ferry-Setup-0.9.0-x64.exe'),
    [string]$ClipDir = (Join-Path $env:TEMP 'ferry-capture\clips')
)
. "$PSScriptRoot\..\lib\Common.ps1"
. "$PSScriptRoot\..\lib\CleanDesktop.ps1"
. "$PSScriptRoot\..\lib\Ffmpeg.ps1"
. "$PSScriptRoot\..\lib\Inno.ps1"

if (-not (Test-Path $Installer)) { throw "installer not found: $Installer (run win-01-download first)" }
$scale = Get-Scale

# What is in front: the SmartScreen box, the security warning, or the setup wizard.
function Get-InstallerStage {
    $f = Get-ForegroundWin
    if (-not $f) { return $null }
    if ($f.ClassName -eq 'TWizardForm' -or $f.Title -match '^Setup - Ferry') { return @{ Kind = 'wizard'; Window = $f } }
    if ($f.Title -match 'Security Warning') { return @{ Kind = 'warning'; Window = $f } }
    $root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$f.Handle)
    if (Find-Control $root -NameLike 'Windows protected your PC' -TimeoutSec 0) { return @{ Kind = 'smartscreen'; Window = $f } }
    $null
}

# A screenshot of a window with rings drawn where the buttons are (rectangles relative to the picture).
function Save-RingedShot($Window, [string]$Name, $Controls, [string[]]$Allow = @()) {
    $f = Get-WindowFrame $Window
    $rings = @()
    $n = 0
    foreach ($c in $Controls) { $n++; $rings += , (@(Get-RelativeRect $c $f) + $(if ($Controls.Count -gt 1) { $n } else { 0 })) }
    Save-WindowShot $Window (Join-Path $RawDir "$Name.png")
    Save-ShotMeta $RawDir $Name @{ rings = $rings; allow = $Allow }
}

function Click-Named($Window, [string]$NameLike, [int]$TimeoutSec = 10) {
    $root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$Window.Handle)
    $c = Find-Control $root -NameLike $NameLike -TimeoutSec $TimeoutSec
    if (-not $c) { throw "control not found: $NameLike" }
    Invoke-Control $c -Visible | Out-Null
    $c
}

Invoke-WithCleanDesktop {
    $clip = $null
    try {
        $sw = [FerryCapture.Native]::ScreenWidth(); $sh = [FerryCapture.Native]::ScreenHeight()
        $cw = [math]::Min([int](900 * $scale), $sw); $ch = [math]::Min([int](700 * $scale), $sh)
        $clip = Start-Clip (Join-Path $ClipDir 'win-smartscreen') ([int](($sw - $cw) / 2)) ([int](($sh - $ch) / 2)) $cw $ch 12

        Write-Step 'starting the installer through Explorer'
        Save-OwnInput
        Start-Process explorer.exe -ArgumentList "`"$Installer`""

        $stage = $null
        $deadline = (Get-Date).AddSeconds(25)
        while ((Get-Date) -lt $deadline) { $stage = Get-InstallerStage; if ($stage) { break }; Start-Sleep -Milliseconds 400 }
        if (-not $stage) { throw 'neither a Windows warning nor Ferry Setup appeared within 25 seconds' }
        Write-Step "stage: $($stage.Kind)"

        $warned = $false
        if ($stage.Kind -eq 'smartscreen') {
            $warned = $true
            $w = $stage.Window
            $root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$w.Handle)
            $more = Find-Control $root -NameLike 'More info' -TimeoutSec 5
            if (-not $more) { throw 'SmartScreen: More info not found' }
            Save-RingedShot $w 'win-02-smartscreen' @($more)
            Start-Sleep -Milliseconds 700
            Invoke-Control $more -Visible | Out-Null
            Start-Sleep 1
            $run = Find-Control ([System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$w.Handle)) -NameLike 'Run anyway' -TimeoutSec 6
            if (-not $run) { throw 'SmartScreen: Run anyway not found after More info' }
            Save-RingedShot $w 'win-03-run-anyway' @($run)
            Start-Sleep -Milliseconds 700
            Invoke-Control $run -Visible | Out-Null
        }
        elseif ($stage.Kind -eq 'warning') {
            $warned = $true
            $w = $stage.Window
            $root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$w.Handle)
            $run = Find-Control $root -Name 'Run' -TimeoutSec 5
            if (-not $run) { throw 'Security Warning: Run not found' }
            Save-RingedShot $w 'win-security-warning' @($run)
            Start-Sleep -Milliseconds 700
            Invoke-Control $run -Visible | Out-Null
        }

        # Ferry Setup.
        $wiz = Wait-ForWindow -Title '^Setup - Ferry' -TimeoutSec 60
        Start-Sleep 2
        if ($warned -and $clip) {
            Start-Sleep 1
            Stop-Clip $clip | Out-Null; $clip = $null
        }
        $root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$wiz.Handle)

        # First page: the licence. Accept it so that Next is live in the picture.
        $accept = Find-Control $root -NameLike 'I accept the agreement' -TimeoutSec 5
        if ($accept) { Invoke-Control $accept | Out-Null; Start-Sleep -Milliseconds 600 }
        $next = Find-Control $root -NameLike '^Next' -TimeoutSec 5
        if (-not $next) { throw 'Setup: Next not found' }
        # The licence text names its public author: that is not the Windows account.
        Save-RingedShot $wiz 'win-04-installer-welcome' @($next) -Allow @('Satwik', 'Basu')
        Invoke-Control $next -Visible | Out-Null
        Start-Sleep 1

        # Tasks page (desktop shortcut stays unticked), then the Ready page.
        $deadline = (Get-Date).AddSeconds(120)
        $finishShot = $false
        while ((Get-Date) -lt $deadline -and -not $finishShot) {
            $root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$wiz.Handle)
            $fin = Find-Control $root -NameLike '^Finish' -TimeoutSec 0
            if ($fin) {
                $launch = Find-Control $root -NameLike 'Launch Ferry' -TimeoutSec 2
                Save-RingedShot $wiz 'win-05-installer-finish' @($fin)
                # Ferry must not start against this account's real data: untick it (checked by pixel), then Finish.
                Write-Step ('launch tick: ' + (Clear-LaunchTick $wiz))
                Invoke-Control $fin -Visible | Out-Null
                $finishShot = $true
                break
            }
            $inst = Find-Control $root -NameLike '^Install$' -TimeoutSec 0
            if ($inst) { Invoke-Control $inst -Visible | Out-Null; Start-Sleep 2; continue }
            $nx = Find-Control $root -NameLike '^Next' -TimeoutSec 0
            if ($nx) { Invoke-Control $nx -Visible | Out-Null; Start-Sleep 1; continue }
            Start-Sleep -Milliseconds 700
        }
        if (-not $finishShot) { throw 'Setup did not reach its last page' }
        # Safety net: if Setup started Ferry anyway, stop it at once (it would use the real profile)
        # and say so. The orchestrator removes anything it created.
        Start-Sleep 4
        $started = Get-Process -Name 'Ferry', 'flet' -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$env:LOCALAPPDATA\Programs\Ferry*" }
        if ($started) {
            $started | ForEach-Object { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue }
            Write-Step 'WARNING: Setup started Ferry; it was stopped'
            $global:LASTEXITCODE = 3
        }
    }
    finally {
        if ($clip) { try { Stop-Clip $clip | Out-Null } catch { } }
    }
}
