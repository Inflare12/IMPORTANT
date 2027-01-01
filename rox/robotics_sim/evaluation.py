"""Evaluation helpers that keep held-out environment seeds disjoint from training."""
from __future__ import annotations


def held_out_seeds(training_seed: int, training_envs: int,
                   evaluation_seed: int, evaluation_envs: int) -> list[int]:
    """Return deterministic evaluation seeds, rejecting overlap with training seeds."""
    if training_envs < 1 or evaluation_envs < 1:
        raise ValueError("Environment counts must be positive.")
    if training_seed < 0 or evaluation_seed < 0:
        raise ValueError("Seeds must be non-negative.")
    trained = set(range(training_seed, training_seed + training_envs))
    evaluated = list(range(evaluation_seed, evaluation_seed + evaluation_envs))
    overlap = trained.intersection(evaluated)
    if overlap:
        raise ValueError(f"Evaluation seeds overlap training seeds: {sorted(overlap)}")
    return evaluated
