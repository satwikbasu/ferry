# Start Edge or Chrome with a throwaway profile, and clean up only what we started.

function Get-BrowserExe([ValidateSet('edge', 'chrome')][string]$Name) {
    $c = if ($Name -eq 'edge') {
        @("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe", "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe")
    } else {
        @("$env:ProgramFiles\Google\Chrome\Application\chrome.exe", "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
          "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe")
    }
    $hit = $c | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $hit) { throw "$Name is not installed" }
    $hit
}

# Fresh profile under %TEMP%, first-run pages off, download folder fixed, window 1280x800 (CSS px).
function Start-FreshBrowser {
    param([string]$Name, [string]$ProfileDir, [string]$DownloadDir, [string]$Url, [int]$X = 80, [int]$Y = 40)
    if (Test-Path $ProfileDir) { Remove-Item $ProfileDir -Recurse -Force }
    New-Item -ItemType Directory -Force -Path "$ProfileDir\Default", $DownloadDir | Out-Null
    $prefs = @{ download = @{ default_directory = $DownloadDir; prompt_for_download = $false }
                browser = @{ show_home_button = $false }
                bookmark_bar = @{ show_on_all_tabs = $false }
                profile = @{ default_content_setting_values = @{ notifications = 2 } } } | ConvertTo-Json -Depth 5
    [IO.File]::WriteAllText("$ProfileDir\Default\Preferences", $prefs)
    $args = @("--user-data-dir=`"$ProfileDir`"", '--no-first-run', '--no-default-browser-check', '--disable-sync',
              '--lang=en-US', "--window-size=1280,800", "--window-position=$X,$Y", '--new-window',
              '--force-renderer-accessibility',   # page content (buttons, switches) is visible to automation
              '--disable-features=msEdgeShoppingUI,EdgeEntraCopilotPageContext,msEdgeSidebar,HubsSidebarEnabled')
    if ($Name -eq 'edge') { $args += '--no-service-autorun', '--hide-sidepanel-button' }
    $args += $Url
    Start-Process -FilePath (Get-BrowserExe $Name) -ArgumentList $args -PassThru
}

# Stop a browser we started, with its helper processes, and delete its profile.
function Stop-FreshBrowser($Proc, [string]$ProfileDir) {
    if ($Proc) { & taskkill.exe /PID $Proc.Id /T /F *> $null }
    Start-Sleep -Milliseconds 800
    if ($ProfileDir -and (Test-Path $ProfileDir)) { Remove-Item $ProfileDir -Recurse -Force -ErrorAction SilentlyContinue }
}

# Process ids of the browser instance started with this profile folder (never the owner's own browser).
function Get-BrowserPids([string]$ProfileDir) {
    $needle = $ProfileDir.ToLower()
    @(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine.ToLower().Contains($needle) } |
        ForEach-Object { [int]$_.ProcessId })
}

# Visible windows of that instance, including title-less pop-ups (the downloads panel).
function Get-BrowserWindows([string]$ProfileDir) {
    $ids = Get-BrowserPids $ProfileDir
    Get-TopWindows | Where-Object { $ids -contains [int]$_.ProcessId }
}

# The main window of that instance (has a title, is large).
function Wait-BrowserWindow([string]$ProfileDir, [string]$Title = '.', [int]$TimeoutSec = 30) {
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    do {
        $w = Get-BrowserWindows $ProfileDir | Where-Object { $_.Title -match $Title -and $_.Width -gt 600 -and $_.Height -gt 400 } | Select-Object -First 1
        if ($w) { return $w }
        Start-Sleep -Milliseconds 400
    } while ((Get-Date) -lt $deadline)
    throw "browser window did not appear ($ProfileDir)"
}

# Find a control in any window of that instance (main window, pop-ups, bubbles).
function Find-BrowserControl([string]$ProfileDir, [hashtable]$Query, [int]$TimeoutSec = 5) {
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    do {
        foreach ($w in (Get-BrowserWindows $ProfileDir)) {
            $e = Find-Control (Get-UiaRoot $w) @Query -TimeoutSec 0
            if ($e) { return $e }
        }
        Start-Sleep -Milliseconds 400
    } while ((Get-Date) -lt $deadline)
    $null
}
