# win-09-uninstall: Settings > Apps > Installed apps, filtered to Ferry, the "..." menu open
# with Uninstall showing (not clicked). Then Ferry is really removed with its own
# uninstaller (silent: it keeps the data folder, which does not exist here anyway).
# The top left of the Settings window shows the account's name and picture: that area is
# blurred; the publisher column names the public author, so that name is allowed in the OCR check.
param(
    [string]$RawDir = (Join-Path $env:TEMP 'ferry-capture\raw')
)
. "$PSScriptRoot\..\lib\Common.ps1"
. "$PSScriptRoot\..\lib\CleanDesktop.ps1"

$installDir = Join-Path $env:LOCALAPPDATA 'Programs\Ferry'
if (-not (Test-Path $installDir)) { throw 'Ferry is not installed' }
$s = Get-Scale

Invoke-WithCleanDesktop {
    $settings = $null
    try {
        Start-Process 'ms-settings:appsfeatures'
        $settings = Wait-ForWindow -Title '^Settings' -Class 'ApplicationFrameWindow' -TimeoutSec 20
        Start-Sleep 3
        Set-WindowBounds $settings 60 30 ([int](1280 * $s)) ([int](800 * $s))
        Set-WindowFront $settings
        Save-OwnInput
        $root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$settings.Handle)

        # The page's own box (not the header's "Find a setting"): found by its automation id.
        $search = Find-Control $root -AutomationId 'SystemSettings_StorageSense_AppSizesListFilter_DisplayStringValue' -TimeoutSec 10
        if (-not $search) { throw 'the Search apps box was not found' }
        Set-ControlText $search 'Ferry' | Out-Null
        Start-Sleep 3
        $root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$settings.Handle)
        $found = Find-Control $root -NameLike '^1 app found|1 app found' -TimeoutSec 6
        if (-not $found) { throw 'the list was not filtered to one app: refusing to open a menu' }
        $more = Find-Control $root -NameLike 'More options' -TimeoutSec 8
        if (-not $more) { throw 'the "..." button for Ferry was not found' }
        Invoke-Control $more -Visible | Out-Null
        Start-Sleep -Milliseconds 1500
        $root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$settings.Handle)
        $uninst = Find-Control $root -Name 'Uninstall' -TimeoutSec 6
        if (-not $uninst) {
            # The menu can be its own pop-up window.
            foreach ($w in (Get-TopWindows)) {
                $e = Find-Control ([System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$w.Handle)) -Name 'Uninstall' -TimeoutSec 0
                if ($e) { $uninst = $e; break }
            }
        }
        $f = Get-WindowFrame $settings
        $rings = @()
        if ($uninst) { $rings += , (@(Get-RelativeRect $uninst $f) + 0) }
        Save-WindowShot $settings (Join-Path $RawDir 'win-09-uninstall.png')
        # Account name and picture: top of the left column.
        Save-ShotMeta $RawDir 'win-09-uninstall' @{ rings = $rings; allow = @('Satwik', 'Basu'); blur = @(, @(0, [int](40 * $s), [int](300 * $s), [int](110 * $s))) }
        Send-Key @(0x1B); Start-Sleep -Milliseconds 600
    }
    finally {
        if ($settings) { Close-Window $settings }
    }

    # Remove Ferry for real.
    $unins = Get-ChildItem $installDir -Filter 'unins*.exe' | Select-Object -First 1
    if (-not $unins) { throw 'the uninstaller was not found' }
    Write-Step 'running the uninstaller silently'
    $p = Start-Process $unins.FullName -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -PassThru -Wait
    Write-Step "uninstaller exit code $($p.ExitCode)"
}
