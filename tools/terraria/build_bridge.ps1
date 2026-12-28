param([string]$TmlDirectory = 'C:/Program Files (x86)/Steam/steamapps/common/tModLoader')
$ErrorActionPreference = 'Stop'
$taskRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$taskSource = Join-Path $PSScriptRoot 'NightreignBridge'
$taskAssembly = Join-Path $taskSource 'bin/Release/net8.0/NightreignBridge.dll'
$taskSave = Join-Path $taskRoot 'extracted/terraria/worker'
New-Item -ItemType Directory -Force "$taskSave/Mods","$taskSave/Worlds" | Out-Null
& dotnet build (Join-Path $taskSource 'NightreignBridge.csproj') --configuration Release --nologo -v q -p:BuildMod=false "-p:TmlDirectory=$TmlDirectory"
if ($LASTEXITCODE -ne 0) { throw 'Bridge failed to compile' }
Push-Location -LiteralPath $TmlDirectory
try {
    & "$TmlDirectory/dotnet/dotnet.exe" tModLoader.dll -server -build $taskSource -eac $taskAssembly -savedirectory $taskSave -tmlsavedirectory $taskSave -nosteam | Select-Object -Last 4
    if ($LASTEXITCODE -ne 0) { throw 'tModLoader could not package the bridge' }
} finally { Pop-Location }
[IO.File]::WriteAllText("$taskSave/Mods/enabled.json", '["NightreignBridge"]')
