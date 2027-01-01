param(
    [string]$GodotExe = "E:\Desktop\Desktop\Godot.exe",
    [string]$PythonExe = "python",
    [ValidateSet("reach", "grasp", "lift", "coordinate", "align", "navigate", "mobile")]
    [string]$Task = "reach",
    [ValidateRange(1, 8)]
    [int]$Count = 1,
    [ValidateRange(1, 100000000)]
    [int]$Steps = 50000,
    [ValidateRange(0, 2147483000)]
    [int]$Seed = 101,
    [ValidateRange(1024, 65000)]
    [int]$Port = 11008,
    [string]$ResumeCheckpoint = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$RunsRoot = Join-Path $PSScriptRoot "runs"
New-Item -ItemType Directory -Force -Path $RunsRoot | Out-Null

if (-not (Test-Path -LiteralPath $GodotExe -PathType Leaf)) {
    throw "Godot executable not found: $GodotExe"
}
if ($ResumeCheckpoint -and -not (Test-Path -LiteralPath $ResumeCheckpoint -PathType Leaf)) {
    throw "Resume checkpoint not found: $ResumeCheckpoint"
}

$Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$RunDir = Join-Path $RunsRoot "overnight_${Task}_${Stamp}"
$LogPath = Join-Path $RunsRoot "overnight_${Task}_${Stamp}.log"
$TranscriptStarted = $false

try {
    Start-Transcript -Path $LogPath -Force | Out-Null
    $TranscriptStarted = $true
    Set-Location $RepoRoot

    Write-Host "ROX overnight training preflight"
    Write-Host "Task: $Task | Environments: $Count | Timesteps: $Steps | Seed: $Seed"
    Write-Host "Run output: $RunDir"
    Write-Host "Log: $LogPath"

    # Import check catches missing Python packages and an unavailable RL Agents submodule.
    & $PythonExe -m rox.robotics_sim.train --help
    if ($LASTEXITCODE -ne 0) {
        throw "Python training dependencies or the upstream Godot RL Agents package are unavailable."
    }

    # Rebuild ignored local evidence from the current model and current renderer.
    $SmokeArgs = @(
        "-m", "rox.robotics_sim.train",
        "--godot", $GodotExe,
        "--task", $Task,
        "--seed", "$Seed",
        "--port", "$Port",
        "--camera-smoke"
    )
    & $PythonExe @SmokeArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Camera smoke test failed. Training was not started."
    }

    & $PythonExe -m pytest -q `
        rox/robotics_sim/test_training_readiness.py `
        rox/robotics_sim/test_policy.py `
        rox/robotics_sim/test_evaluation.py
    if ($LASTEXITCODE -ne 0) {
        throw "Focused ROX training-contract tests failed. Training was not started."
    }

    $TrainArgs = @(
        "-m", "rox.robotics_sim.train",
        "--godot", $GodotExe,
        "--task", $Task,
        "--count", "$Count",
        "--steps", "$Steps",
        "--seed", "$Seed",
        "--port", "$Port",
        "--output", $RunDir
    )
    if ($ResumeCheckpoint) {
        $TrainArgs += @("--resume", $ResumeCheckpoint)
    }

    & $PythonExe @TrainArgs
    if ($LASTEXITCODE -ne 0) {
        throw "ROX training exited with code $LASTEXITCODE. Check the transcript and saved checkpoints."
    }

    Write-Host "Training finished. Run artifacts: $RunDir"
}
finally {
    if ($TranscriptStarted) {
        Stop-Transcript | Out-Null
    }
}
