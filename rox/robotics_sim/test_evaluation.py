import pytest

from .evaluation import held_out_seeds


def test_held_out_seeds_are_deterministic_and_disjoint():
    assert held_out_seeds(10, 4, 100, 3) == [100, 101, 102]


@pytest.mark.parametrize("evaluation_seed", [10, 11, 12, 13])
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
