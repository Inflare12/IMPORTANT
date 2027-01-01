# ROX training report

## Method

The trainer uses the upstream Godot RL Agents protocol and Stable Baselines3
PPO. Each environment is a separate Godot process running the main robot.
Training observes simulator state, including joint angles, the target and the
lower end effector. Actions control the three arms and chassis. The place task
adds a goal and a lifted-state flag to its observations.

Episodes terminate on task success, a fall or a 600-physics-tick timeout.
Rewards include distance improvement, a time cost, collision penalties and
a terminal reward. Grasp, lift, place and coordination use physics contact or
object state to determine success. This privileged information is confined to
training and verification. Visual deployment has a different observation
distribution and has not established policy reliability.

## Measured runs

The following runs used two independent training processes and separate
evaluation seeds beginning at 3001. Each row used 256 training timesteps and
two evaluation episodes. These small samples are insufficient to establish
generalization.

| Task | Successes | Mean return |
| --- | ---: | ---: |
| Grasp | 2/2 | 7.443 |
| Lift | 0/2 | 4.828 |
| Place | 0/2 | -1.222 |
| Coordinate | 0/2 | -1.245 |
| Align | 1/2 | 2.078 |
| Navigate | 0/2 | 0.121 |
| Mobile | 0/2 | 0.121 |

These runs are stored locally under `rox/robotics_sim/runs/<task>-v3` and
`<task>-v3-eval`. A separate 4,096-step full-action reaching run at
`reach-final-03` scored 0/10 on seed 3001 with mean return -4.868.
The run directory includes `policy.zip`, checkpoint archives and
`episodes.csv`. Evaluation directories contain `evaluation.json`.
Run outputs are excluded from Git to keep large model files local.

A focused 4,096-step reaching run at `reach-focused-05` scored 6/10 on
separate seed 3001, with mean return 2.758. Its directory includes
`run_config.json`, `rollouts.jsonl`, checkpoints and episode metrics.
For reaching, focused action mode leaves unrelated joints and the chassis stopped.
The focused navigation run `navigate-focused-01` used 4,096 steps and scored
3/10 on seed 3001, with mean return 7.634.

The focused curriculum transferred the reaching checkpoint through 1,024
additional steps each of grasp, lift and mobile training. On seed 3001,
`grasp-curriculum-01` scored 6/10 with mean return 3.093,
`lift-curriculum-01` scored 0/10 with mean return 0.001, and
`mobile-curriculum-01` scored 0/10 with mean return 2.913.

The `lift-shaped-01` run resumed the grasp checkpoint for 4,096 additional
steps with height and pinch rewards. It scored 0/10 on seed 3001, with mean
return -1.764. A graphical deployment of `reach-focused-05` completed one
vision-staged reaching attempt successfully. This single attempt does not
establish generalization.

## Interpretation

The grasp and alignment results are encouraging only as smoke tests. Lift,
placement, coordinated motion and navigation did not succeed in the sampled
evaluations. These policies are not ready for autonomous deployment. The
scripted vision-guided controller has separate physical integration tests.
Training longer, tuning rewards and evaluating more seeds are necessary.

## Further training

Use the commands in `ROX_RUN_GUIDE.md`. `--focused` masks actions unrelated to
the current task. `--resume` transfers a compatible checkpoint into a new
training run with the same action mode. Place has a different observation
space and cannot directly load the other task policies. The Windows script
`rox/scripts/train_rox_curriculum.ps1` runs and evaluates a reach, grasp, lift
and mobile curriculum in a new directory. Its results still require review.
