from pathlib import Path

import pytest
import yaml

from rox.robotics.vision_training import validate_detection_dataset


def make_dataset(tmp_path: Path, config: dict) -> Path:
    (tmp_path / "images" / "train").mkdir(parents=True)
    (tmp_path / "images" / "val").mkdir(parents=True)
    path = tmp_path / "dataset.yaml"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    return path


def test_dataset_validator_resolves_local_splits_and_removes_download_hook(tmp_path):
    data = make_dataset(tmp_path, {
        "path": ".",
        "train": "images/train",
        "val": "images/val",
        "nc": 2,
        "names": ["bottle", "cup"],
        "download": "https://example.invalid/dataset.zip",
    })
    config = validate_detection_dataset(data)
    assert config["path"] == str(tmp_path.resolve())
    assert config["train"] == "images/train"
    assert config["val"] == "images/val"
    assert "download" not in config


def test_dataset_validator_rejects_missing_split_paths(tmp_path):
    data = make_dataset(tmp_path, {
        "train": "images/train",
        "val": "images/missing",
        "names": ["bottle"],
    })
    with pytest.raises(FileNotFoundError, match="val path"):
        validate_detection_dataset(data)


def test_dataset_validator_rejects_class_count_mismatch(tmp_path):
    data = make_dataset(tmp_path, {
        "train": "images/train",
        "val": "images/val",
        "nc": 3,
        "names": ["bottle", "cup"],
    })
    with pytest.raises(ValueError, match="match"):
        validate_detection_dataset(data)


def test_dataset_validator_rejects_non_contiguous_class_indices(tmp_path):
    data = make_dataset(tmp_path, {
        "train": "images/train",
        "val": "images/val",
        "names": {0: "bottle", 2: "cup"},
    })
    with pytest.raises(ValueError, match="contiguous"):
        validate_detection_dataset(data)


def test_dataset_validator_rejects_non_mapping_yaml(tmp_path):
    data = tmp_path / "dataset.yaml"
    data.write_text("- not\n- a mapping\n", encoding="utf-8")
    with pytest.raises(ValueError, match="mapping"):
        validate_detection_dataset(data)


def test_dataset_validator_rejects_missing_yaml(tmp_path):
    with pytest.raises(FileNotFoundError):
        validate_detection_dataset(tmp_path / "missing.yaml")
