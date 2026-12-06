# win-06-start-menu: Start with "Ferry" typed into search, Ferry as best match.
# Ferry must already be installed. Nothing is launched: the menu is closed with Esc.
# The account name and picture sit in the footer of the Start menu; the picture is cropped above it.
param([string]$RawDir = (Join-Path $env:TEMP 'ferry-capture\raw'))
. "$PSScriptRoot\..\lib\Common.ps1"
. "$PSScriptRoot\..\lib\CleanDesktop.ps1"

function Test-StartOpen { $f = Get-ForegroundWin; $f -and $f.ClassName -eq 'Windows.UI.Core.CoreWindow' -and $f.Title -match '^(Search|Start)$' }

Invoke-WithCleanDesktop {
    try {
        # The Windows key toggles: make sure Start/Search is closed first.
        if (Test-StartOpen) { Send-Key @(0x1B); Start-Sleep -Milliseconds 500; if (Test-StartOpen) { Send-Key @(0x1B); Start-Sleep -Milliseconds 500 } }
        if (Test-StartOpen) { throw 'could not close Start before starting' }
        Send-Key @(0x5B)                      # Windows key
        $start = Wait-ForegroundWin -Title '^(Search|Start)$' -Class 'Windows.UI.Core.CoreWindow' -TimeoutSec 8
        if (-not $start) { throw 'Start did not open' }
        Start-Sleep -Milliseconds 800
        Send-Text 'Ferry'
        Start-Sleep 6          # results load and the panel finishes fading in
        $start = Get-ForegroundWin
        $root = Get-UiaRoot $start
        $item = Find-Control $root -NameLike '^Ferry' -Type ListItem -TimeoutSec 6
        $f = Get-WindowFrame $start
        $meta = @{}
        if ($item) { $meta.rings = @(, (@(Get-RelativeRect $item $f) + 0)) }
        # The panel only: the frame includes a margin where the desktop (and its icon names) shows.
        $m = [int](16 * (Get-Scale) / 1.25); $meta.crop = @($m, $m, ($f.Width - 2 * $m), ($f.Height - 2 * $m))
        # Other results (files, folders) can show personal names: cover the left column below Ferry's row.
        # Left column below the first result ("Best match"): by the row's position when it is found,
        # otherwise by the panel's proportions.
        if ($item) {
            $ir = Get-RelativeRect $item $f
            $y0 = $ir[1] + $ir[3] + 12
            $meta.cover = @(, @(($ir[0] - 8), $y0, ($ir[2] + 16), ($f.Height - $y0 - 40)))
        } else {
            $meta.rings = @(, @([int]($f.Width * 0.046), [int]($f.Height * 0.231), [int]($f.Width * 0.39), [int]($f.Height * 0.077), 0))
            $meta.cover = @(, @([int]($f.Width * 0.046), [int]($f.Height * 0.32), [int]($f.Width * 0.395), [int]($f.Height * 0.635)))
        }
        Save-WindowShot $start (Join-Path $RawDir 'win-06-start-menu.png')
        Save-ShotMeta $RawDir 'win-06-start-menu' $meta
    }
    finally {
        $n = 0
        while ((Test-StartOpen) -and $n -lt 3) { Send-Key @(0x1B); Start-Sleep -Milliseconds 500; $n++ }
    }
}
