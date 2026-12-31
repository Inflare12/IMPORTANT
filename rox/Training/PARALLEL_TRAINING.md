# ROX parallel visual training

This runner launches one independent Godot training process per worker and
trains one shared PPO policy from all workers using Stable-Baselines3
`SubprocVecEnv`.

Each worker has its own:
- Godot scene and TCP bridge port;
- seeded environment profile and obstacle layout;
- robot, target, episode state and LiDAR physics world.

Each worker is pinned to its own profile for the whole run, including episode
resets. The robot stays in that area's world; only its target and episode state
reset. Profiles include office, hospital
corridor, classroom, warehouse, residential room, narrow corridor, dynamic
obstacles and larger layouts.

## Run

From the `rox` project directory:

```powershell
python scripts/train_parallel_visual_policy.py --godot "$Godot" --vision-model "<absolute path to best.pt>" --n-envs 2 --minutes 20
```

Each worker opens its own Godot GUI window because the current vision policy
uses rendered camera frames. Start with two workers on a desktop with limited
RAM. Increase to four only if memory and GPU headroom are available.

## LiDAR rendering

LiDAR measurements are physics ray queries. The green debug rays are rendered
on visual layer 20. ROX RGB cameras are restricted to visual layer 1, so the
debug rays do not appear in camera images and cannot become YOLO detections.
The rays remain visible in the editor's 3D viewport.

## Important scope boundary

This runner is parallel SB3 PPO over the existing Gymnasium-to-Godot bridge.
It is **not yet a native Godot RL Agents plugin integration**: the current
scene does not yet use that framework's AIController/SyncManager interface.
The current reward/task is still a reach-target benchmark. Parallel workers
do not magically make it full mobile navigation, physical arm contact, payload
transport or autonomous multi-task manipulation.

Before calling this production-ready, validate the Godot scene in the editor,
check the camera captures and LiDAR masks, run a short two-worker smoke test,
and inspect learning curves and success rates. The visual model and training
runner added here have not been runtime-tested in this commit.
