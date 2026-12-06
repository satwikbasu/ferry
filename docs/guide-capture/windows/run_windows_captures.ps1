# Take every Windows picture for the guide, in a safe order, and prove nothing is left behind.
#
#   powershell -ExecutionPolicy Bypass -File run_windows_captures.ps1 [-Tag v0.9.0] [-Only win-07-folder-picker] [-DryRun]
#
# Needs: no administrator rights; Smart App Control off (it refuses the unsigned installer);
# "Check apps and files" on if you want the blue SmartScreen box; nobody using the mouse or
# keyboard for about 30 to 45 minutes (the run stops a shot if somebody does).
# (The tray icon is not captured: Ferry only shows it while a migration is running.)
# Afterwards run:  python docs/guide-capture/windows/finish.py --clips
param(
    [string]$Tag = 'v0.9.0-rc2',
    [string[]]$Only = @(),
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$temp = Join-Path $env:TEMP 'ferry-capture'
$raw = Join-Path $temp 'raw'
New-Item -ItemType Directory -Force -Path $raw | Out-Null

$order = @(
    @{ Name = 'win-01-download';      Script = 'win-01-download.ps1';      Args = @('-Tag', $Tag) },
    @{ Name = 'win-02-05-installer';  Script = 'win-02-05-installer.ps1';  Args = @() },
    @{ Name = 'win-06-start-menu';    Script = 'win-06-start-menu.ps1';    Args = @() },
    @{ Name = 'win-07-folder-picker'; Script = 'win-07-folder-picker.ps1'; Args = @() },
    @{ Name = 'win-09-uninstall';     Script = 'win-09-uninstall.ps1';     Args = @() }
)
if ($Only.Count) { $order = $order | Where-Object { $Only -contains $_.Name } }

function Get-CredentialTargets { (& cmdkey.exe /list 2>$null) | Where-Object { $_ -match 'Target:' } | ForEach-Object { ($_ -replace '^\s*Target:\s*', '').Trim() } }
function Get-State {
    $keys = foreach ($b in 'Google\Chrome', 'Microsoft\Edge', 'BraveSoftware\Brave-Browser', 'Chromium', 'Vivaldi') {
        if (Test-Path "HKCU:\Software\$b\NativeMessagingHosts\io.github.satwikbasu.ferry") { $b }
    }
    [pscustomobject]@{
        InstallDir  = Test-Path "$env:LOCALAPPDATA\Programs\Ferry"
        UninstallKey = [bool](Get-ChildItem 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall' -ErrorAction SilentlyContinue | Where-Object { $_.PSChildName -like '*281C7DE7*' })
        StartMenu   = [bool](Get-ChildItem "$env:APPDATA\Microsoft\Windows\Start Menu\Programs" -Recurse -Filter 'Ferry*.lnk' -ErrorAction SilentlyContinue)
        DataDir     = Test-Path "$env:USERPROFILE\.ferry"
        LegacyDir   = Test-Path "$env:USERPROFILE\.playlist_migrator"
        HostKeys    = @($keys) -join ','
        Credentials = @(Get-CredentialTargets | Where-Object { $_ -match 'ferry' }) -join ';'
        Running     = (@(Get-Process -Name 'Ferry', 'flet' -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$env:LOCALAPPDATA\Programs\Ferry*" } | ForEach-Object { $_.Id }) -join ',')
    }
}

$sac = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\CI\Policy' -ErrorAction SilentlyContinue).VerifiedAndReputablePolicyState
$before = Get-State
Write-Host ("Smart App Control state: {0} (0 = off)" -f $sac)
Write-Host ("State before: " + ($before | ConvertTo-Json -Compress))
if ($sac -eq 1) { throw 'Smart App Control is on: it blocks the unsigned installer. Turn it off in Windows Security first.' }
if ($before.DataDir -or $before.InstallDir -or $before.Running) {
    if (-not $Only.Count) { throw 'Ferry is already installed or has data here. Remove it first so the pictures show a fresh install.' }
}
if ($DryRun) { $order | ForEach-Object { Write-Host "would run $($_.Script) $($_.Args -join ' ')" }; return }

$failed = @()
foreach ($step in $order) {
    $ok = $false
    foreach ($try in 1..2) {
        Write-Host "=== $($step.Name) (try $try)"
        # A failing shot writes to stderr: keep going and judge by the exit code and the text.
        $ErrorActionPreference = 'Continue'
        $out = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $here "shots\$($step.Script)") @($step.Args) 2>&1 | ForEach-Object { "$_" }
        $code = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        $out | ForEach-Object { Write-Host "  $_" }
        if ($code -eq 0 -and -not ($out -match 'UserInputDetected|Exception')) { $ok = $true; break }
        if ($out -match 'UserInputDetected') { Write-Host 'The mouse or keyboard was used: stopping the whole run.'; $failed += $step.Name; break }
        Start-Sleep 3
    }
    if (-not $ok) { $failed += $step.Name; if ($failed -contains 'UserInput') { break } }
}

# What is left?
$after = Get-State
Write-Host ("State after:  " + ($after | ConvertTo-Json -Compress))
$dirty = @()
foreach ($p in 'InstallDir', 'UninstallKey', 'StartMenu', 'DataDir', 'LegacyDir') { if ($after.$p) { $dirty += $p } }
if ($after.HostKeys) { $dirty += "HostKeys($($after.HostKeys))" }
if ($after.Credentials -ne $before.Credentials) { $dirty += 'Credentials' }
if ($after.Running) { $dirty += "Running($($after.Running))" }
if ($failed.Count) { Write-Host ("FAILED shots: " + ($failed -join ', ')) } else { Write-Host 'All shots ran.' }
if ($dirty.Count) { Write-Host ("LEFT BEHIND: " + ($dirty -join ', ')) } else { Write-Host 'Nothing left behind.' }
