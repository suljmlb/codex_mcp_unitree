# G1 with two Dex3 hands

The Dex3 preview lets the operator inspect a standing robot, watch each finger joint move and check its measured angle. The robot has 29 body joints and seven rotary joints per hand. It uses the same free pelvis, kitchen, sensors and SONIC-Gear balance controller as the main simulator.

## Run the simulation on this Mac

Use a regular interactive terminal in the project checkout.

```sh
cd /Users/sul_jmlb/Desktop/codex_mcp_unitree
./simulate --hands dex3 --whole-body --scene bottle
```

1. Open the private observer link printed by the simulator. The model on the left uses encoder and inertial readings. Drag to orbit, scroll to zoom or Shift-drag vertically to reframe. Inspect the head image and finger angles. The robot diagram comes from the encoders and IMU.
2. Press **Return in the terminal** when ready. The check moves one simulated joint at a time to a signed 15° target and back to 0°. It compares each resulting encoder reading to its target with a 2° tolerance. The sequence takes about 17 simulated seconds. The selected joint is highlighted in the table.
3. **Stop check** or **Esc** interrupts the sequence. Simulated balance continues. The fingers hold their measured positions. Pressing Return starts a new check from the beginning.
4. Press **Control-C** in the terminal to end the simulator and let the recording finish. The printed run directory contains private setup metadata, history and a continuous head RGB video under `recordings/`.

Omit `--whole-body` to restore the historical three-camera preview. In that mode, use `--scene dial`, `--scene drawer` or `--scene navigation` for the other fixtures. A private `--seed` repeats setup. Use `--port 8772` if port 8771 is busy. The joint check is unscored. A separate [Dex3 bottle study](dex3-bottle-study.md) enables a planner and private scoring with an explicit condition. During the joint check the supervisor publishes no MCP connection descriptor and the observer accepts only Stop. Existing `./pilot`, automatic trials, previous experiences, task guidance and benchmark results are specific to Dex1. Plain `./simulate` still selects Dex1.

## Model and measurements

The default hand model is the ScaleBridge asset already in the Astra harness, under `$G1_HARNESS/third_party/scalebfm/ScaleBridge/scalebridge/data/robot/g1_29dof/g1_29dof_dex3.xml`. The relative `meshes/` directory must be present. The optional `G1_DEX3_XML` override expects the same model structure and names. No ScaleBridge service, robot SDK or network middleware runs. The other [Mac dependencies](../README.md#reference-dependencies) are unchanged.

[World construction](../scripts/world.py) replaces each wrist yaw assembly, including the fixed palm inertia, finger links, collision geometry and motors. It removes the Dex1 slides, meshes and coupling constraints. No object attachment or grasp detector is present. The [standing profile](dex3-s0.md) compiles only the head camera. The following wrist mounts apply only to the historical configuration. In each wrist yaw frame, the mount is 32 mm forward, 63 mm inward and 112 mm up with a nominal 46° downward pitch and 76° vertical field of view. Mount jitter is applied during scene construction. The camera bodies and their brackets have no modeled mass or collision shape.

| Channel indices within each hand | Left | Right |
|---|---|---|
| 0–2 | Thumb 0, 1, 2 | Thumb 0, 1, 2 |
| 3–4 | Middle 0, 1 | Index 0, 1 |
| 5–6 | Index 0, 1 | Middle 0, 1 |

The internal order follows the [Unitree XR retargeting example](https://github.com/unitreerobotics/xr_teleoperate/blob/main/assets/unitree_hand/unitree_dex3.yml). The model lists middle before index on both sides. The [plant](../scripts/plant.py) looks up joints and actuators by name and verifies their pairing. Confirm the actual hand revision and channel mapping separately before implementing a hardware adapter.

The [isolated controller](../scripts/system0.py) still receives only noisy motor and inertial samples and a bounded objective. The 500 Hz Dex3 packet uses `<4B7d92f` (428 bytes). Seven doubles carry a coordinated hand target. Scalar commands pad the remaining six doubles with zeros. The first 64 floats are the usual body and IMU measurements. The next 14 are left then right positions in radians, followed by 14 rates in radians per second. The reply uses `<BB66f` (266 bytes) with 14 hand efforts in place of two jaw efforts. The 50 Hz locomotion policy still consumes six rows of 86 features. The controller uses the bare nominal mechanism for unloaded gravity and the wrist yaw origin for arm kinematics. It has no designated point for grasping.

The [joint check](../scripts/dex3.py) uses a simulation-only position servo and the model's effort limits. Finger noise and one-tick delay currently follow the simulated arm encoders. The observer displays measured degrees. The planner in a bottle trial can request a hand target with `set_hand`. The bridge reports measured angles. There is no jaw gap, binary grip, tactile reading or grasp claim.

## Verification and hardware preparation

Run the headless tests without signing in or starting a pilot.

```sh
scripts/runtime -m pytest -c scripts/physics.ini -q --tb=short -p no:cacheprovider scripts/test_dex3.py
```

The tests run the controller in-process with serialized packets, real ONNX policies and MuJoCo physics. They cover model assembly, camera geometry, encoder delay and mapping, isolated movements, limits, Stop, history and the HTTP access rules. The private visibility test uses geometry only during testing. The live simulator always requires the sandboxed worker. Test the normal launcher separately for the macOS sandbox, loopback listener, live RGB renderer and recording.

On 22 December 2026 the headless check completed on bottle seed 122, dial seed 51, drawer seed 4 and navigation seed 23. All 14 joints responded in each run. Each final reading was within 0.74° of zero. These checks cover unloaded motion only.

Before planning hardware motion, identify the installed G1 and hand revisions, head camera and firmware. Start with a read-only comparison of joint identities, signs, zero points, ranges, timestamps and update rates. Measure the head camera transform and check for occlusion. Validate contact behavior, payload, motor limits, control latency and independent protective controls separately. The simulator gains, test angles and software Stop have no hardware validation.
