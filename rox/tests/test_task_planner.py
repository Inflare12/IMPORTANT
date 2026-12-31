from rox.robotics.task_planner import parse_task


def test_parse_single_base_motion():
    task = parse_task("move forward for 2 seconds")
    assert task is not None
    assert len(task.steps) == 1
    assert task.steps[0].action[:3] == (0.0, -1.0, 0.0)
    assert task.steps[0].seconds == 2.0


def test_parse_compound_motion_and_arm_commands():
    task = parse_task("raise left arm for 1 second and then turn right for 0.5 seconds")
    assert task is not None
    assert len(task.steps) == 2
    assert task.steps[0].action[5] == 0.65
    assert task.steps[1].action[2] == -1.0


def test_arm_selector_and_turret_mapping():
    task = parse_task("extend floor arm then rotate turret left")
    assert task is not None
    assert task.steps[0].action[16] == 0.65
    assert task.steps[1].action[3] == -0.65


def test_reject_unsupported_or_oversized_sequences():
    assert parse_task("pick up the red cup") is None
    assert parse_task("move forward then fly then turn left") is None
    assert parse_task(" and ".join(["move forward"] * 7)) is None


def test_duration_is_bounded():
    task = parse_task("move forward for 999 seconds")
    assert task is not None
    assert task.steps[0].seconds == 3.0


def test_common_spoken_base_synonyms():
    for phrase in ("go straight", "move ahead", "please go forward", "hey rox go forward"):
        task = parse_task(phrase)
        assert task is not None, phrase
        assert task.steps[0].action[1] == -1.0

    for phrase in ("reverse", "go back", "move backward"):
        task = parse_task(phrase)
        assert task is not None, phrase
        assert task.steps[0].action[1] == 1.0


def test_spoken_arm_variants_map_to_existing_joint_axes():
    cases = {
        "lift the left arm": 5,
        "move the right arm up": 10,
        "move the floor arm out": 16,
        "move the left arm in": 6,
    }
    for phrase, index in cases.items():
        task = parse_task(phrase)
        assert task is not None, phrase
        assert task.steps[0].action[index] != 0.0


def test_spoken_turret_variant_and_polite_prefix():
    task = parse_task("please spin the top left")
    assert task is not None
    assert task.steps[0].action[3] == -0.65


def test_unsupported_natural_language_stays_rejected():
    assert parse_task("go to the kitchen") is None
    assert parse_task("pick up the red cup") is None
    assert parse_task("move forward quickly and safely") is None
