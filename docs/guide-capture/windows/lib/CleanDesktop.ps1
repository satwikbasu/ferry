# Put the desktop in a known, guide-friendly state for a block of work, and ALWAYS
# put everything back afterwards (try/finally), even when the block throws.
#
#   Invoke-WithCleanDesktop { ...captures... }
#
# What it changes (all per-user, no administrator rights, all restored):
#   - Light mode: HKCU Personalize AppsUseLightTheme / SystemUsesLightTheme = 1
#   - Pop-up notifications off: HKCU PushNotifications ToastEnabled = 0
#   - Other windows minimised (Shell "show desktop"), then brought back
# What it does not do: desktop icons are left alone (no reliable reversible switch),
# and nothing about SmartScreen or Smart App Control is ever touched.

$script:PersonalizeKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize'
$script:ToastKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\PushNotifications'

function Get-RegValueOrNull($Path, $Name) {
    try { (Get-ItemProperty -Path $Path -Name $Name -ErrorAction Stop).$Name } catch { $null }
}

function Set-RegValueOrRemove($Path, $Name, $Value) {
    if ($null -eq $Value) { Remove-ItemProperty -Path $Path -Name $Name -ErrorAction SilentlyContinue }
    else {
        if (-not (Test-Path $Path)) { New-Item -Path $Path -Force | Out-Null }
        Set-ItemProperty -Path $Path -Name $Name -Value $Value -Type DWord
    }
}

function Get-DesktopState {
    [pscustomobject]@{
        Apps   = Get-RegValueOrNull $script:PersonalizeKey 'AppsUseLightTheme'
        System = Get-RegValueOrNull $script:PersonalizeKey 'SystemUsesLightTheme'
        Toast  = Get-RegValueOrNull $script:ToastKey 'ToastEnabled'
    }
}

function Restore-DesktopState($State) {
    Set-RegValueOrRemove $script:PersonalizeKey 'AppsUseLightTheme' $State.Apps
    Set-RegValueOrRemove $script:PersonalizeKey 'SystemUsesLightTheme' $State.System
    Set-RegValueOrRemove $script:ToastKey 'ToastEnabled' $State.Toast
    [FerryCapture.Native]::BroadcastSettingChange('ImmersiveColorSet')
}

function Invoke-WithCleanDesktop([scriptblock]$Body, [switch]$KeepWindows) {
    $before = Get-DesktopState
    Write-Step ("desktop before: apps={0} system={1} toast={2}" -f $before.Apps, $before.System, $before.Toast)
    $shell = New-Object -ComObject Shell.Application
    $minimised = $false
    try {
        Set-RegValueOrRemove $script:PersonalizeKey 'AppsUseLightTheme' 1
        Set-RegValueOrRemove $script:PersonalizeKey 'SystemUsesLightTheme' 1
        Set-RegValueOrRemove $script:ToastKey 'ToastEnabled' 0
        [FerryCapture.Native]::BroadcastSettingChange('ImmersiveColorSet')
        Start-Sleep -Milliseconds 800
        if (-not $KeepWindows) { $shell.MinimizeAll(); $minimised = $true; Start-Sleep -Milliseconds 600 }
        Save-OwnInput
        & $Body
    }
    finally {
        Restore-DesktopState $before
        if ($minimised) { try { $shell.UndoMinimizeAll() } catch { } }
        $after = Get-DesktopState
        Write-Step ("desktop restored: apps={0} system={1} toast={2}" -f $after.Apps, $after.System, $after.Toast)
    }
}
