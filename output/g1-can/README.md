# Measured comparison · head RGB to a simulated G1 grasp

This example uses the older measured planner. For the main experiment, see [live Codex over MCP](../../monday/LIVE_CODEX.md). That session chooses each movement from a new head image without measuring the scene.

[Watch the run at 3× speed](transfer.mp4) · [View the original observation](head.jpg) · [Inspect the plan and data](report.json) · [Compare example trials](cases.json)

![The left Dex3 hand carrying the can](lift.jpg)

The agent in the development session received a new simulated head JPEG through the project's stdio MCP server. Before looking at the simulator coordinates it called `plan_grasp` with the can at [271, 555] and the chosen area on the page at [505, 607]. Both axes are normalized to 0–1000. The rendering intentionally simplifies the empty red can. The external view and the lift plot are produced afterward for scoring.

The selected pixels went to the same head-image planner used by the operator's task client. It estimated the can centre, generated a left-arm trajectory for the Dex3 side grasp, and checked the dry case and six loaded cases. The disconnected test adapter ran the real task stream and guard against simulated feedback. It supplied the release signal only in the simulated support phase. No live controller was attached. The original MCP planning response was a proposal. This test did not send an image to a separate cloud CLI participant or ask an agent to command a physical G1.

| Quantity | Simulated observation |
|---|---|
| Maximum lift above tabletop | 53.8 mm |
| Minimum clearance during carry | 49.9 mm |
| Minimum digits in contact during transport | 3 |
| Maximum can tilt | 1.7° |
| Margin between base and printed green boundary after settling | 38.1 mm |
| Stable after withdrawal | 3.1 seconds |

![The can upright on the paper after withdrawal](placed.jpg)

The cylinder and robot base move freely in MuJoCo. The simulation models gravity, the 43 named actuators, Balance ONNX inference, a 40 ms upper-body reference horizon and estimated joint gains. It uses simplified contacts, a rigid cylinder and a known level table. Real cameras, can dents, finger friction, backlash, force feedback, driver timing, cable clearance and stopping require physical evaluation. Earlier tests included failed grasps and rejected layouts. The example cases are selected regression checks. They cannot establish a success rate.

## Replay

On the Linux kit choose **L → 1**, then **L → 9** for the reference picture or **m → 4** after CLI sign-in for a new Codex selection. Both physics runs use a disconnected container. The latter sends one synthetic picture to Codex. The reference setup uses a slightly different camera and can position from the video.

For a developer replay of this exact selection, use a local Python environment with MuJoCo 3.3.1, NumPy, OpenCV, SciPy and ONNX Runtime. From the repository root the following commands run offline and regenerate the JSON. Add `--video /tmp/g1.mp4` to the last line on a machine with a MuJoCo graphics context to render the two views.

```sh
vendor=$(mktemp -d)
python3 -m zipfile -e monday/G1-runtime.zip "$vendor"
python3 tools/render_can.py "$vendor"
```

The `truth` and `camera` fields configure the test world. The planner receives a JPEG, two selected image points, setup dimensions and joint and inertial feedback. The saved profile contains simulated values for inspection only. There is no command to load it into a real session.
