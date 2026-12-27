# G1 course replays

Download any replay and open it in a browser. Each HTML file includes the simulation samples. Choose **Play replay** or drag the slider. The orange path comes from the simulated feet. The green path is the estimate from joint and inertial readings available to the route controller. The dashed path is the nominal target. On a pivot, the large arc indicates angle, while the small path near the start shows foot drift.

- [Turn left 180°](turn180/replay.html)
- [Turn left 360°](turn360/replay.html)
- [Walk left 1 m, right 2 m, left 1 m](side/replay.html)
- [Walk a forward left circle](circle/replay.html)

These are individual offline runs using MuJoCo 3.2.6 on an Apple Silicon Mac, the packaged G1 and Dex3 geometry on a level plane, NVIDIA interpolation and the pinned Balance and Walk models. The controller applies heading feedback. The circle schedule was tuned on this simulated floor. Ground truth enters the report only. A recorded completion means the command ended and the simulated controller settled. It does not establish real-world accuracy or safe stopping.

To repeat the suite, run `sh monday.sh` on the prepared Linux laptop, choose **L → 1**, then **b → 1**. Use **b → 3** for your local reports. See [TASKS.md](../../monday/TASKS.md) section A2 for physical procedures and the [Linux handoff](../../HANDOFF.md) for implementation details.
