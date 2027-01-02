import pytest

from .evaluation import ENVIRONMENT_SEED_STRIDE, held_out_seeds, validate_resume_config


def test_held_out_seeds_are_deterministic_and_disjoint():
    assert held_out_seeds(10, 4, 100, 3) == [
        100, 100 + ENVIRONMENT_SEED_STRIDE, 100 + 2 * ENVIRONMENT_SEED_STRIDE
    ]


@pytest.mark.parametrize("evaluation_seed", [
    10,
    10 + ENVIRONMENT_SEED_STRIDE,
    10 + 2 * ENVIRONMENT_SEED_STRIDE,
    10 + 3 * ENVIRONMENT_SEED_STRIDE,
])
def test_held_out_seeds_reject_training_overlap(evaluation_seed):
    with pytest.raises(ValueError, match="overlap"):
        held_out_seeds(10, 4, evaluation_seed, 1)


@pytest.mark.parametrize("training_envs,evaluation_envs", [(0, 1), (1, 0)])
def test_held_out_seeds_require_positive_environment_counts(training_envs, evaluation_envs):
    with pytest.raises(ValueError, match="positive"):
        held_out_seeds(1, training_envs, 100, evaluation_envs)


def test_held_out_seeds_reject_negative_seed():
    with pytest.raises(ValueError, match="non-negative"):
        held_out_seeds(1, 1, -1, 1)


def test_held_out_seeds_allow_adjacent_non_overlapping_range():
    assert held_out_seeds(10, 4, 9, 1) == [9]


@pytest.mark.parametrize("source,task,focused,shaped", [
    ({"task": "reach", "focused": False, "shaped": False}, "grasp", False, False),
    ({"task": "reach", "focused": False, "shaped": False}, "reach", True, False),
    ({"task": "reach", "focused": False, "shaped": False}, "reach", False, True),
])
def test_resume_rejects_changed_task_or_training_semantics(source, task, focused, shaped):
    with pytest.raises(ValueError):
        validate_resume_config(source, task, focused, shaped)


def test_resume_accepts_identical_training_semantics():
    validate_resume_config(
        {"task": "reach", "focused": False, "shaped": True},
        "reach", False, True,
    )
