param([string]$TmlDirectory = 'C:/Program Files (x86)/Steam/steamapps/common/tModLoader')
$ErrorActionPreference = 'Stop'
$taskRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$taskSource = Join-Path $PSScriptRoot 'NightreignArenaExporter'
$taskAssembly = Join-Path $taskSource 'bin/Release/net8.0/NightreignArenaExporter.dll'
$taskSave = Join-Path $taskRoot 'extracted/terraria/exporter_build'
if (-not (Test-Path -LiteralPath (Join-Path $TmlDirectory 'tModLoader.dll'))) { throw 'tModLoader installation not found' }
& dotnet build (Join-Path $taskSource 'NightreignArenaExporter.csproj') --configuration Release --nologo -p:BuildMod=false "-p:TmlDirectory=$TmlDirectory"
if ($LASTEXITCODE -ne 0) { throw 'Arena export helper failed to compile' }
Push-Location -LiteralPath $TmlDirectory
try {
    & dotnet tModLoader.dll -server -build $taskSource -eac $taskAssembly -savedirectory $taskSave -tmlsavedirectory $taskSave -nosteam
    if ($LASTEXITCODE -ne 0) { throw 'tModLoader could not package the exporter' }
} finally { Pop-Location }
Write-Output (Join-Path $taskSave 'Mods/NightreignArenaExporter.tmod')
