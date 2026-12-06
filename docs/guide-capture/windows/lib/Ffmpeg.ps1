# Screen recording and ffmpeg.
#
# Preferred: a portable ffmpeg under %TEMP% (never installed, never committed),
# checked against its published SHA256. Windows 11 with Smart App Control on refuses
# to run it ("An Application Control policy has blocked this file"). Then clips are
# recorded as JPEG frames by FerryCapture.Recorder (pointer drawn) and encoded by
# the orchestrator with any other ffmpeg (WSL, docker).

$script:FfmpegVersion = '9.1'
# Official "essentials" build from gyan.dev (the build the ffmpeg site links to). The
# SHA256 is published next to it on the same site; the GitHub copy of the same
# release is tried if gyan.dev is down, and is checked against the same hash.
$script:FfmpegZipUrls = @('https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip',
    "https://github.com/GyanD/codexffmpeg/releases/download/$($script:FfmpegVersion)/ffmpeg-$($script:FfmpegVersion)-essentials_build.zip")
$script:FfmpegShaUrl  = 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip.sha256'
$script:FfmpegDir     = Join-Path $env:TEMP 'ferry-capture\ffmpeg'

# Returns the path of ffmpeg.exe, downloading and verifying it on first use.
function Get-PortableFfmpeg {
    $marker = Join-Path $script:FfmpegDir "$($script:FfmpegVersion).ok"
    $exe = Get-ChildItem $script:FfmpegDir -Recurse -Filter ffmpeg.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ((Test-Path $marker) -and $exe) { return $exe.FullName }
    New-Item -ItemType Directory -Force -Path $script:FfmpegDir | Out-Null
    $zip = Join-Path $script:FfmpegDir 'ffmpeg.zip'
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $ProgressPreference = 'SilentlyContinue'
    $published = (([string](Invoke-WebRequest -UseBasicParsing -Uri $script:FfmpegShaUrl).Content) -split '\s+')[0].Trim().ToLower()
    $actual = $null
    foreach ($u in $script:FfmpegZipUrls) {
        try { Invoke-WebRequest -UseBasicParsing -Uri $u -OutFile $zip } catch { continue }
        $actual = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
        if ($actual -eq $published) { break }
    }
    if ($actual -ne $published) { Remove-Item $zip -Force -ErrorAction SilentlyContinue; throw "ffmpeg SHA256 mismatch: got $actual, published $published" }
    Expand-Archive -Path $zip -DestinationPath $script:FfmpegDir -Force
    Remove-Item $zip -Force
    Set-Content $marker "sha256 $actual"
    (Get-ChildItem $script:FfmpegDir -Recurse -Filter ffmpeg.exe | Select-Object -First 1).FullName
}

# True when the portable ffmpeg can actually run here.
function Test-PortableFfmpeg {
    try { $f = Get-PortableFfmpeg; & $f -version *> $null; return ($LASTEXITCODE -eq 0) } catch { return $false }
}

# Record a screen region, pointer included, as JPEG frames in $FramesDir until Stop-Clip.
function Start-Clip([string]$FramesDir, [int]$X, [int]$Y, [int]$W, [int]$H, [int]$Fps = 15) {
    if (Test-Path $FramesDir) { Remove-Item $FramesDir -Recurse -Force }
    $rec = New-Object FerryCapture.Recorder
    $rec.Start($X, $Y, $W, $H, $FramesDir, $Fps)
    [pscustomobject]@{ Recorder = $rec; Dir = $FramesDir }
}

# Stop and write frames.txt (frame rate actually achieved) next to the frames.
function Stop-Clip($Clip) {
    $Clip.Recorder.Stop()
    if ($Clip.Recorder.Error) { throw "recording failed: $($Clip.Recorder.Error)" }
    $fps = [math]::Round($Clip.Recorder.Frames / [math]::Max($Clip.Recorder.Seconds, 0.1), 2)
    Set-Content (Join-Path $Clip.Dir 'frames.txt') "$fps"
    Write-Step "recorded $($Clip.Recorder.Frames) frames, $fps fps"
    $Clip.Dir
}
