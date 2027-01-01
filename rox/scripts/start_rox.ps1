param(
    [string]$Godot = $env:ROX_GODOT_BIN,
    [string]$Python = "",
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$AssistantArgs
)
$ErrorActionPreference = "Stop"
$Project = Split-Path -Parent $PSScriptRoot
if (-not $Godot) { $Godot = "godot" }
if (-not $Python) {
    $LocalPython = Join-Path $Project "robotics_sim/.venv/Scripts/python.exe"
    if (Test-Path $LocalPython) { $Python = $LocalPython } else { $Python = "python" }
}
Push-Location $Project
try {
    & $Python -m robotics_sim.launch --godot $Godot @AssistantArgs
    if ($LASTEXITCODE -ne 0) { throw "ROX exited with code $LASTEXITCODE" }
} finally {
    Pop-Location
}
