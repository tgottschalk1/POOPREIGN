# Run a command at BelowNormal CPU priority (agent batch jobs while the user works): tools\lowrun.ps1 <exe> <args...>
# Output goes to the console; exit code is the command's.
param([Parameter(Mandatory = $true)][string]$Exe, [Parameter(ValueFromRemainingArguments = $true)][string[]]$Rest)
$p = Start-Process -FilePath $Exe -ArgumentList $Rest -NoNewWindow -PassThru
$null = $p.Handle  # keeps ExitCode readable after exit
try { $p.PriorityClass = 'BelowNormal' } catch {}
$p.WaitForExit()
exit $p.ExitCode
