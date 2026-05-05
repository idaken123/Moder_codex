param(
  [string]$HostAddress = "127.0.0.1",
  [int]$Port = 18088
)

$Root = Split-Path -Parent $PSScriptRoot
$LocalPython = Join-Path $Root "pybundle\python.exe"
$BundledPython = "C:\Users\伊田轩\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
$Python = if (Test-Path $LocalPython) {
  $LocalPython
} elseif (Test-Path $BundledPython) {
  $BundledPython
} else {
  "python"
}
$Packages = Join-Path $Root ".python_packages"

if (Test-Path $Packages) {
  $env:PYTHONPATH = "$Packages;$Root;$env:PYTHONPATH"
} else {
  $env:PYTHONPATH = "$Root;$env:PYTHONPATH"
}

Set-Location $Root
Write-Host "Using Python: $Python"
Write-Host "Serving http://$HostAddress`:$Port"
& $Python -m uvicorn math_modeling_agent.main:app --host $HostAddress --port $Port
