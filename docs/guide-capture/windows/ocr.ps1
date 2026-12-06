# Usage: powershell -File ocr.ps1 -Image a.png [-Out words.json]
# Prints the words found in an image as JSON (used by privacy.py).
param([Parameter(Mandatory)][string]$Image, [string]$Out)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\lib\Ocr.ps1"
$words = @(Get-OcrWords (Resolve-Path $Image).Path)
$json = ConvertTo-Json -InputObject $words -Depth 3 -Compress
if ($Out) { Set-Content -Path $Out -Value $json -Encoding UTF8 } else { $json }
