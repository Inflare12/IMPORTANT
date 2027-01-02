"""Evaluation helpers that keep held-out environment seeds disjoint from training."""
from __future__ import annotations

# training_batch.gd assigns each environment a deterministic seed offset of 1009.
ENVIRONMENT_SEED_STRIDE = 1009


def held_out_seeds(training_seed: int, training_envs: int,
                   evaluation_seed: int, evaluation_envs: int) -> list[int]:
    """Return the exact per-environment seeds used by Godot, rejecting overlap."""
    if training_envs < 1 or evaluation_envs < 1:
        raise ValueError("Environment counts must be positive.")
    if training_seed < 0 or evaluation_seed < 0:
        raise ValueError("Seeds must be non-negative.")
    trained = {training_seed + i * ENVIRONMENT_SEED_STRIDE
               for i in range(training_envs)}
    evaluated = [evaluation_seed + i * ENVIRONMENT_SEED_STRIDE
                 for i in range(evaluation_envs)]
    overlap = trained.intersection(evaluated)
    if overlap:
        raise ValueError(f"Evaluation seeds overlap training seeds: {sorted(overlap)}")
    return evaluated

def validate_resume_config(source: dict, task: str, focused: bool, shaped: bool) -> None:
    """Reject PPO resumes that silently change task or reward semantics."""
    if source.get("task") != task:
        raise ValueError("Resume requires the exact same task; task rewards are not interchangeable.")
    if bool(source.get("focused", False)) != focused:
        raise ValueError("Resume with the same control mode as the source checkpoint.")
    if bool(source.get("shaped", False)) != shaped:
        raise ValueError("Resume with the same reward-shaping mode as the source checkpoint.")
