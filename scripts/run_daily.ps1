param(
    [string]$Python = "python",
    [string]$Config = "",
    [switch]$Quiet
)

$ErrorActionPreference = "Stop"
$env:PYTHONIOENCODING = "utf-8"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root

$argList = @("-m", "wsi", "run")
if ($Config) { $argList += @("--config", $Config) }
if ($Quiet) { $argList += "--quiet" }

& $Python @argList
exit $LASTEXITCODE
