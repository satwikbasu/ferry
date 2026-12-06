# Helpers for the Inno Setup wizard (class TWizardForm).

# The "Launch Ferry" tick box sits inside a custom list (TNewCheckListBox) that Windows
# accessibility does not expose, so it is found by the list's class and clicked by position.
# A pixel check proves the box really is empty afterwards (a ticked box is filled blue).
function Clear-LaunchTick($Wizard) {
    $root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$Wizard.Handle)
    $list = $null
    foreach ($e in $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)) {
        if ($e.Current.ClassName -eq 'TNewCheckListBox' -and -not $e.Current.IsOffscreen) { $list = $e; break }
    }
    if (-not $list) { throw 'the Launch Ferry list was not found on the last page' }
    $r = $list.Current.BoundingRectangle
    $k = (Get-Scale) / 1.25
    $x = [int]($r.X + 11 * $k); $y = [int]($r.Y + 15 * $k)
    function Test-Ticked([int]$X, [int]$Y) {
        $bmp = [FerryCapture.Native]::CaptureRect($X - 5, $Y - 5, 10, 10)
        try { $blue = 0
              foreach ($dx in 0..9) { foreach ($dy in 0..9) { $p = $bmp.GetPixel($dx, $dy); if ($p.B -gt 150 -and $p.R -lt 90) { $blue++ } } }
              $blue -gt 15 } finally { $bmp.Dispose() }
    }
    if (-not (Test-Ticked $x $y)) { return 'already empty' }
    Click-At $x $y
    Start-Sleep -Milliseconds 700
    Move-Pointer ($x + 200) ($y + 120)        # away from the box so hover does not colour it
    Start-Sleep -Milliseconds 300
    if (Test-Ticked $x $y) { throw 'the Launch Ferry box is still ticked after the click' }
    'cleared'
}
