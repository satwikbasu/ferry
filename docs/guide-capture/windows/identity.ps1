# Prints, as JSON, the strings that must never appear in a guide picture: the Windows
# user name, the account's display name, the computer name and any sign-in e-mail.
# Read only. Used by privacy.py; the values are never written to a file.
$ErrorActionPreference = 'SilentlyContinue'
$terms = New-Object System.Collections.Generic.List[string]
$terms.Add($env:USERNAME); $terms.Add($env:COMPUTERNAME)
$acct = Get-CimInstance Win32_UserAccount -Filter "Name='$env:USERNAME' AND Domain='$env:COMPUTERNAME'"
if ($acct -and $acct.FullName) { $terms.Add($acct.FullName) }
$ident = Get-ChildItem 'HKCU:\Software\Microsoft\IdentityCRL\UserExtendedProperties' | ForEach-Object { $_.PSChildName }
foreach ($i in $ident) { if ($i) { $terms.Add($i) } }
$cache = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Authentication\LogonUI' | Select-Object -ExpandProperty LastLoggedOnDisplayName
if ($cache) { $terms.Add($cache) }
ConvertTo-Json -InputObject @($terms | Where-Object { $_ } | Select-Object -Unique) -Compress
