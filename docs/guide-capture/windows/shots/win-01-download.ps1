# win-01-download: Edge (fresh profile) opens the website's install page and clicks its download button,
# so the file carries the real Mark of the Web, then shows the downloads panel.
# The installer is left in -DownloadDir for the next shots; the SHA256 is checked against
# the release's SHA256SUMS.
param(
    [string]$Tag = 'v0.9.0',
    [string]$Repo = 'satwikbasu/ferry',
    [string]$Page = 'https://satwikbasu.github.io/ferry/install-windows.html',
    [string]$LinkText = 'Download Ferry for Windows',
    [string]$RawDir = (Join-Path $env:TEMP 'ferry-capture\raw'),
    [string]$WorkDir = (Join-Path $env:TEMP 'ferry-capture\win-01')
)
. "$PSScriptRoot\..\lib\Common.ps1"
. "$PSScriptRoot\..\lib\CleanDesktop.ps1"
. "$PSScriptRoot\..\lib\Browser.ps1"

# The button on the page downloads the newest release under a name without the version.
$file = 'Ferry-Setup-x64.exe'
$page = $Page
$assetUrl = "https://github.com/$Repo/releases/latest/download/$file"
$dl = Join-Path $WorkDir 'dl'
$profile = Join-Path $WorkDir 'profile'
$proc = $null
# A leftover file would make the browser save the new one as "(1)" and the check below would read the old one.
if (Test-Path $dl) { Remove-Item $dl -Recurse -Force }

Invoke-WithCleanDesktop {
    try {
        Write-Step "opening $page"
        $proc = Start-FreshBrowser -Name edge -ProfileDir $profile -DownloadDir $dl -Url $page
        $win = Wait-BrowserWindow $profile -TimeoutSec 40
        Set-WindowBounds $win 80 40 ([int](1280 * (Get-Scale))) ([int](800 * (Get-Scale)))
        Set-WindowFront $win
        Start-Sleep 4
        Save-OwnInput

        # Click the asset link on the page if the page exposes it, else go to its address.
        $link = Find-BrowserControl $profile @{ NameLike = [regex]::Escape($LinkText); Type = 'Hyperlink' } -TimeoutSec 8
        if ($link) { Write-Step "clicking '$LinkText'"; Invoke-Control $link | Out-Null }
        else {
            Write-Step 'the download button was not found on the page; opening its address'
            # A new tab, so the release page stays in the tab behind the downloads panel.
            $tab = Find-BrowserControl $profile @{ NameLike = 'Install Ferry'; Type = 'TabItem' } -TimeoutSec 5
            if ($tab) { Invoke-Control $tab | Out-Null }
            Send-Key @(0x11, 0x54); Start-Sleep -Milliseconds 800; Send-Text $assetUrl; Send-Key @(0x0D)
        }

        # Edge may hold an unsigned program back: press Keep, then Keep anyway.
        $dest = Join-Path $dl $file
        $deadline = (Get-Date).AddSeconds(150)
        $openFile = $null
        $pressed = 0
        while ((Get-Date) -lt $deadline) {
            $openFile = Find-BrowserControl $profile @{ NameLike = '^Open file$' } -TimeoutSec 1
            if ($openFile -and (Test-Path $dest)) { break }
            foreach ($n in 'Keep anyway', 'Keep') {
                $b = Find-BrowserControl $profile @{ Name = $n; Type = 'Button' } -TimeoutSec 1
                if ($b) {
                    Write-Step "pressing $n"
                    if (-not $pressed -and $n -eq 'Keep') {
                        # The warning every visitor sees: a picture of just that box, ring on Keep.
                        $r = Get-ControlRect $b; $k = (Get-Scale) / 1.25
                        $x0 = [int]($r.X - 66 * $k); $y0 = [int]($r.Y - 159 * $k)
                        Save-RegionShot $x0 $y0 ([int](487 * $k)) ([int](229 * $k)) (Join-Path $RawDir 'win-01b-edge-keep.png')
                        Save-ShotMeta $RawDir 'win-01b-edge-keep' @{ rings = @(, @(($r.X - $x0), ($r.Y - $y0), $r.Width, $r.Height, 0)) }
                    }
                    $pressed++
                    Invoke-Control $b -Visible | Out-Null; Start-Sleep 2; break
                }
            }
            Start-Sleep 2
        }
        if (-not (Test-Path $dest)) { throw "the download did not finish: $dest" }
        Start-Sleep 1

        # If the download was started from the address bar, close the empty tab it left.
        if (-not $link) {
            $big = Wait-BrowserWindow $profile
            Set-WindowFront $big
            Send-Key @(0x11, 0x57); Start-Sleep -Milliseconds 1500
        }
        # Edge closes its downloads panel after Keep: open it again so the finished download shows.
        $openFile = Find-BrowserControl $profile @{ NameLike = '^Open file$' } -TimeoutSec 2
        if (-not $openFile) {
            $big = Wait-BrowserWindow $profile
            Set-WindowFront $big
            Send-Key @(0x11, 0x4A); Start-Sleep 2
            $openFile = Find-BrowserControl $profile @{ NameLike = '^Open file$' } -TimeoutSec 5
        }
        $big = Wait-BrowserWindow $profile
        Set-WindowFront $big
        $shot = Join-Path $RawDir 'win-01-download.png'
        $s = Get-Scale
        $fr = Get-WindowFrame $big
        Save-RegionShot $fr.X $fr.Y $fr.Width ([int]([math]::Min($fr.Height, 500 * $s))) $shot
        $br = if ($openFile) { $openFile.Current.BoundingRectangle } else { $null }
        if ($openFile -and -not $br.IsEmpty -and -not [double]::IsInfinity($br.X)) {
            $ctl = Get-ControlRect $openFile
            # The page is a public GitHub page: its owner name is not private.
            Save-ShotMeta $RawDir 'win-01-download' @{ rings = @(, @(($ctl.X - $fr.X), ($ctl.Y - $fr.Y), $ctl.Width, $ctl.Height, 0)); allow = @('satwik', 'satwikbasu', 'basu') }
        }

        # Check the file against the release's SHA256SUMS.
        $sums = (Invoke-WebRequest -UseBasicParsing "https://github.com/$Repo/releases/download/$Tag/SHA256SUMS").Content
        $sums = if ($sums -is [byte[]]) { [Text.Encoding]::ASCII.GetString($sums) } else { [string]$sums }
        $want = ($sums -split "`n" | Where-Object { $_ -match [regex]::Escape($file) } | Select-Object -First 1) -split '\s+' | Select-Object -First 1
        $got = (Get-FileHash $dest -Algorithm SHA256).Hash.ToLower()
        if ($want.ToLower() -ne $got) { throw "SHA256 mismatch for $file (release: $want, downloaded: $got)" }
        Write-Step "SHA256 matches SHA256SUMS ($got)"
        $zone = Get-Content "$dest`:Zone.Identifier" -ErrorAction SilentlyContinue
        Write-Step ("Mark of the Web: " + ($zone -join ' '))
    }
    finally {
        Stop-FreshBrowser $proc $profile
    }
}
