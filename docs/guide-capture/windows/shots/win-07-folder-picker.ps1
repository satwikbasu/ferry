# win-07-folder-picker: Chrome (fresh profile) on chrome://extensions, Developer mode on,
# Load unpacked, the folder location typed into the picker's address bar, Enter.
# The picture shows the folder's contents with Select Folder ready. Nothing is loaded:
# the picker is cancelled and the throwaway profile is deleted.
# Ferry must be installed (the folder is %LOCALAPPDATA%\Programs\Ferry\extension).
param(
    [string]$RawDir = (Join-Path $env:TEMP 'ferry-capture\raw'),
    [string]$WorkDir = (Join-Path $env:TEMP 'ferry-capture\win-07'),
    [string]$FolderText = '%LOCALAPPDATA%\Programs\Ferry\extension'
)
. "$PSScriptRoot\..\lib\Common.ps1"
. "$PSScriptRoot\..\lib\CleanDesktop.ps1"
. "$PSScriptRoot\..\lib\Browser.ps1"

if (-not (Test-Path ([Environment]::ExpandEnvironmentVariables($FolderText)))) { throw "the extension folder does not exist: $FolderText (install Ferry first)" }
$profile = Join-Path $WorkDir 'profile'
$proc = $null

Invoke-WithCleanDesktop {
    try {
        $proc = Start-FreshBrowser -Name chrome -ProfileDir $profile -DownloadDir (Join-Path $WorkDir 'dl') -Url 'chrome://extensions'
        $win = Wait-BrowserWindow $profile -TimeoutSec 40
        Set-WindowBounds $win 80 40 ([int](1280 * (Get-Scale))) ([int](800 * (Get-Scale)))
        Set-WindowFront $win
        Start-Sleep 3
        Save-OwnInput
        # Chrome can open on its New Tab page whatever address it was given: go there by hand.
        if ((Get-BrowserWindows $profile | Select-Object -First 1).Title -notmatch 'Extensions') {
            Send-Key @(0x11, 0x4C); Start-Sleep -Milliseconds 500
            Send-Text 'chrome://extensions'; Send-Key @(0x0D)
            $win = Wait-BrowserWindow $profile -Title 'Extensions' -TimeoutSec 20
            Start-Sleep 2
        }

        $dev = Find-BrowserControl $profile @{ NameLike = '^Developer mode'; Type = 'Button' } -TimeoutSec 10
        if (-not $dev) { throw 'Developer mode switch not found' }
        $on = $null
        if ($dev.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$on) -and $on.Current.ToggleState -eq 'On') { }
        else { Invoke-Control $dev -Visible | Out-Null; Start-Sleep 2 }
        $load = Find-BrowserControl $profile @{ NameLike = '^Load unpacked'; Type = 'Button' } -TimeoutSec 10
        if (-not $load) { throw 'Load unpacked not found' }
        Invoke-Control $load -Visible | Out-Null

        $dlg = Wait-ForWindow -Title 'Select the extension directory' -TimeoutSec 20
        Start-Sleep 2
        Set-WindowFront $dlg
        # Alt+D puts the cursor in the dialog's address bar; typing the path and Enter opens the folder.
        Send-Key @(0x12, 0x44); Start-Sleep -Milliseconds 600
        Send-Key @(0x11, 0x41)
        Send-Text $FolderText
        Start-Sleep -Milliseconds 700
        Send-Key @(0x0D)
        Start-Sleep 2

        $root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$dlg.Handle)
        $sel = Find-Control $root -NameLike '^Select Folder' -TimeoutSec 6
        $addr = Find-Control $root -NameLike '^Address' -TimeoutSec 4
        $f = Get-WindowFrame $dlg
        $rings = @()
        if ($addr) { $rings += , (@(Get-RelativeRect $addr $f) + 1) }
        if ($sel)  { $rings += , (@(Get-RelativeRect $sel $f) + 2) }
        Save-WindowShot $dlg (Join-Path $RawDir 'win-07-folder-picker-paste.png')
        Save-ShotMeta $RawDir 'win-07-folder-picker-paste' @{ rings = $rings }

        # Leave without choosing anything.
        $cancel = Find-Control $root -Name 'Cancel' -TimeoutSec 3
        if ($cancel) { Invoke-Control $cancel | Out-Null } else { Send-Key @(0x1B) }
        Start-Sleep 1
    }
    finally {
        Stop-FreshBrowser $proc $profile
    }
}
