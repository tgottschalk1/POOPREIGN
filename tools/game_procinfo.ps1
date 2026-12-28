# Read-only process facts the agent launch guard needs (tools/game_guard.sh). One line per running nightreign.exe:
#   PID|creation yyyyMMddHHmmss|parent PID|parent image name
# Windows reuses PIDs, so a parent created AFTER its child cannot be that child's launcher: it is reported as "?" and
# can never be mistaken for causal ancestry. "now" prints the current time in the same format (a launch start mark).
#   powershell -NoProfile -File tools\game_procinfo.ps1 games|now
param([string]$Action = "games")
$ErrorActionPreference = "SilentlyContinue"
if ($Action -eq "now") { (Get-Date).ToString('yyyyMMddHHmmss'); exit 0 }
Get-CimInstance Win32_Process -Filter "Name='nightreign.exe'" | ForEach-Object {
    $p = $_
    $par = Get-CimInstance Win32_Process -Filter "ProcessId=$($p.ParentProcessId)"
    $pname = if ($par -and $par.CreationDate -le $p.CreationDate) { $par.Name } else { '?' }
    '{0}|{1}|{2}|{3}' -f $p.ProcessId, $p.CreationDate.ToString('yyyyMMddHHmmss'), $p.ParentProcessId, $pname
}
