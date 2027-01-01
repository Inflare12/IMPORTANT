# ROX Project Completion Report

**Audit date:** 2027-01-02  
**Audited revision:** `fix/rox-policy-no-scripted-staging` (starting revision `fd97dcbb`)  
**Status:** Prototype — not production-ready

## Completion estimate

**Approximately 40% overall (engineering estimate, not a test-derived metric).** This measures implementation progress toward the stated goal of a genuinely learning-based mobile manipulator; it does not mean 40% of real-world capability has been demonstrated.

## Verified from source

- Godot/PPO training and evaluation orchestration exists.
- A PPO deployment runner and observation/action shape checks exist.
- The normal assistant motion path still uses deterministic task-control logic.
- Primary red-object detection is HSV/connected-component segmentation, not learned perception.
- No source audit evidence establishes a trained checkpoint passing held-out evaluation.
- Placement policy deployment is explicitly unsupported by the current 25-value inference contract.
- Existing documentation identifies missing sim-to-real, observation-parity, robustness, and evaluation work.

## Changes made after the initial audit

- Added an opt-in learned-task dispatcher for simulator navigation and pickup. Pickup requires separate grasp and lift checkpoints and stops immediately if either stage fails.
- Added `--policy-dir` so physical tasks can be routed through named PPO checkpoints without silently falling back to the deterministic task controller.
- Missing checkpoints and unsupported learned tasks fail closed; learned placement remains explicitly unsupported.
- PPO deployment now requires a checkpoint file and matching `run_config.json` task/focused metadata.
- Added unit tests for missing checkpoints, sequential grasp/lift behavior, unsupported placement, and checkpoint metadata validation.
- Documented the learned-policy mode and checkpoint naming in the ROX README.

These are source changes only. The new tests and simulator integration have not yet been executed in this environment, and no trained checkpoint has been evaluated here.

## Remaining acceptance gates

1. Replace primary motion perception with a trained, evaluated vision model and quantify performance under lighting, occlusion, and pose variation.
2. Define and test one versioned observation/action contract shared by training and inference.
3. Train task policies with randomized environments; publish checkpoint metadata and held-out success, collision, drop, and safety-intervention metrics.
4. Route supported user tasks through learned policies by default; deterministic code may only enforce transparent safety constraints.
5. Complete coordinated mobile manipulation, including navigation, grasp, lift, and placement, with repeatable evaluation.
6. Run the full test suite and CI; resolve failures and document reproducible setup.
7. Validate mechanical clearances, stability, emergency stop, and hardware safety before any real-world operation.

## Verification limits

This report is a source-level audit of the repository branch. Tests, training runs, simulator behavior, hardware behavior, and production deployment were **not executed or independently verified** during this audit. Therefore no capability is marked complete solely because implementation code exists.

**Conclusion:** ROX is not finished. Do not describe it as autonomous, production-ready, or hardware-safe until the acceptance gates above have passing evidence.
