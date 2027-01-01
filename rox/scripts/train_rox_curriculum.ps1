param(
    [Parameter(Mandatory = $true)][string]$Godot,
    [string]$Python = "",
    [Parameter(Mandatory = $true)][string]$RunRoot,
    [int]$Steps = 1024,
    [int]$Count = 2
)
$ErrorActionPreference = "Stop"
$Project = Split-Path -Parent $PSScriptRoot
if (-not $Python) { $Python = Join-Path $Project "robotics_sim/.venv/Scripts/python.exe" }
if (Test-Path -LiteralPath $RunRoot) { throw "RunRoot must be a new directory." }
New-Item -ItemType Directory -Path $RunRoot | Out-Null
$Train = Join-Path $Project "robotics_sim/train.py"
$Previous = ""
foreach ($Task in @("reach", "grasp", "lift", "mobile")) {
    $Output = Join-Path $RunRoot $Task
    $Arguments = @($Train, '--godot', $Godot, '--task', $Task, '--focused', '--count', "$Count", '--steps', "$Steps", '--output', $Output)
    if ($Previous) { $Arguments += @('--resume', $Previous) }
    & $Python @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Training failed at $Task." }
    $Previous = Join-Path $Output "policy.zip"
    $Evaluation = Join-Path $RunRoot "$Task-eval"
    & $Python $Train --godot $Godot --task $Task --seed 3001 --count $Count --episodes 10 --evaluate $Previous --output $Evaluation
    if ($LASTEXITCODE -ne 0) { throw "Evaluation failed at $Task." }
}
