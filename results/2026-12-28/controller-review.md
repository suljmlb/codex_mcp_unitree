# Controller, SDK2 and workstation findings · 28 December 2026

[Day summary](../../docs/g1-lab-day-2026-12-28.md) · [Hardware and operator report](../../docs/g1-physical-setup-2026-12-28.md) · [GEAR-SONIC evidence](sonic-evidence.md) · [Research checklist](../../docs/sonic-preflight-research.md)

## What “unconfirmed controller profile” meant here

A profile specifies how a model output becomes a command to each physical
joint. It includes joint order, sign, zero, target scaling, limits and gains.
Stiffness determines the response to position error. Damping determines the
response to velocity error. Behavior also depends on the motor firmware,
the load on the joint and the support acting on the body.

We could identify the local base gain tables. The missing link was evidence
that the complete configuration was reviewed for this particular G1 with its
installed firmware, actuator revisions and passive attachments. We found no
evidence of a specific firmware incompatibility. The two zero version fields
could not identify the release. The [Unitree message definition](https://github.com/unitreerobotics/unitree_sdk2_python/blob/master/unitree_sdk2py/idl/unitree_hg/msg/dds_/_LowState_.py)
has separate version and machine fields and space for 35 motor states. The
observer found voltage and temperature in slots 0–28. A message layout or
machine code cannot substitute for the custodian's release record.

## Which NVIDIA files were examined

The workstation checkout was [NVIDIA revision b4cf756](https://github.com/NVlabs/GR00T-WholeBodyControl/tree/b4cf75638c628dc3308004058f15a55914e18e46/gear_sonic_deploy)
from 29 August 2026. Paths below start in `gear_sonic_deploy/`. A separate
tactile checkout was present. The [six-file manifest](gear-sonic.sha256)
matched the local encoder, decoder, observation YAML, planner, policy header
and C++ binary. The [workstation inventory](../../docs/g1-physical-setup-2026-12-28.md#which-software-was-used)
covers the GPU stack, Python environments, cache names and model prefix.

| Additional file or static data | SHA-256 |
| --- | --- |
| `deploy.sh` | `95065fc5b0c95b44f7e25af7789af8842259f814ce1f3cf36348336bcc53d90e` |
| `src/g1/g1_deploy_onnx_ref/src/g1_deploy_onnx_ref.cpp` | `adcd05aa6abdde2f849ac3cfef6971f629a6972b680d78fb959b7eb5d8649f33` |
| Compiled stiffness table, symbol `_ZL3kps` | `a35505967626cb7275e1e2fbcf06003ad933f7117f7eae73cfeb5efd8af07be2` |
| Compiled damping table, symbol `_ZL3kds` | `1fb2d03f0611ce57730eda52cfc8eb71597f5bb27cc113048c08391fa8ba4429` |

The disconnected check used the ELF sections and symbol table of
`target/release/g1_deploy_onnx_ref` to locate each 116-byte array. Each
contained 29 little-endian 32-bit floats. All 58 values were positive and
matched the base values computed from the [installed policy header](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/b4cf75638c628dc3308004058f15a55914e18e46/gear_sonic_deploy/src/g1/g1_deploy_onnx_ref/include/policy_parameters.hpp).
The same base definitions appeared in the [later header](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/gear_sonic_deploy/src/g1/g1_deploy_onnx_ref/include/policy_parameters.hpp).
This identifies the bytes on disk. It leaves the actual command stream,
library and engine selection during the walk unverified.

### Three configuration issues to keep separate

1. **Model location.** The installed launcher defaulted to `policy/release`,
   where the ONNX pair was missing. It appends suffixes to a common prefix.
   The installed pair shares `policy/sonic_v1_1/model` and belongs with the
   YAML in that directory. The default YAML differs. A Python environment
   change cannot repair the C++ relative path. The first reported launch
   ended with exit 134 after a missing decoder. A forward lunge was selected
   at frame zero among 13 examples. There is no evidence that it played.
2. **Version-specific scaling.** The [NVIDIA model card](https://nvlabs.github.io/GR00T-WholeBodyControl/model_card.html)
   discusses optional 1.5× ankle pitch stiffness and damping for v1.1.
   The [later policy code](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/gear_sonic_deploy/src/g1/g1_deploy_onnx_ref/src/g1_deploy_onnx_ref.cpp#L3145-L3165)
   applies scaling to policy output for the ankle pitch joints at indices
   4 and 10. Its [startup](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/1e1ec4f5f27e6c3e03048f693bd7c60cce04afda/gear_sonic_deploy/src/g1/g1_deploy_onnx_ref/src/g1_deploy_onnx_ref.cpp#L2762-L2793)
   still uses the base arrays. The installed launcher predates those options
   and can interpret an unknown argument as an interface. No new scaling
   setting was chosen. The public example does not settle this device's
   compatibility.
3. **Separate CPU benchmark.** The [negative waist pitch damping warning](../../monday/NATIVE.md#physical-operator-only)
   applies to the pinned Decoupled WBC real-mode path. That is a different
   controller. Keep its review and guards with that build.

## How to interpret the installed controller

The following observations come from the pinned source. Rates are nominal.
No synchronized timing trace from the physical walk was available.

| Stage | Observed design and consequence |
| --- | --- |
| [Startup and ownership](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/b4cf75638c628dc3308004058f15a55914e18e46/gear_sonic_deploy/src/g1/g1_deploy_onnx_ref/src/g1_deploy_onnx_ref.cpp#L2247-L2280) | The constructor can release an existing mode before loading motions. A loader error can occur after the previous owner has relinquished control. |
| [Timing](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/b4cf75638c628dc3308004058f15a55914e18e46/gear_sonic_deploy/src/g1/g1_deploy_onnx_ref/src/g1_deploy_onnx_ref.cpp#L2164-L2168) | Planner 10 Hz, policy/control 50 Hz, input 100 Hz and writer 500 Hz. One target may be published repeatedly between control updates. |
| [Initialization](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/b4cf75638c628dc3308004058f15a55914e18e46/gear_sonic_deploy/src/g1/g1_deploy_onnx_ref/src/g1_deploy_onnx_ref.cpp#L2722-L2779) | Each target blends the current measured joint angle with its default as the elapsed fraction rises over three seconds. The code checks for a reading but lacks the age check used later. It calls the hand close/open routines too. Verify which interfaces are active with passive hands. |
| [Policy command](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/b4cf75638c628dc3308004058f15a55914e18e46/gear_sonic_deploy/src/g1/g1_deploy_onnx_ref/src/g1_deploy_onnx_ref.cpp#L3105-L3135) | The model output is mapped to joint targets. The installed code uses base stiffness and damping. The policy can move joints outside the requested shoulder. |
| [Clip completion](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/b4cf75638c628dc3308004058f15a55914e18e46/gear_sonic_deploy/src/g1/g1_deploy_onnx_ref/src/g1_deploy_onnx_ref.cpp#L3374-L3397) | Ordinary file playback ends by clearing play, resetting the cursor and requesting a heading reset. The writer can remain active. Streamed motion has a different end condition. |
| [Writer and graceful exit](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/b4cf75638c628dc3308004058f15a55914e18e46/gear_sonic_deploy/src/g1/g1_deploy_onnx_ref/src/g1_deploy_onnx_ref.cpp#L2657-L2720) | The writer publishes the buffered body command and calls the hand writer. A graceful stop requests damping. An exception, lost network or power failure may take a different path. |

The reported input problems also depend on the selected backend. A ZMQ
manager expects command messages. A keyboard heading change does not identify
the selected gait. The keyboard handler decays stored momentum by a factor
of 0.999 per input tick. At 100 Hz a value of one takes about 23 s to
fall below 0.1. This calculation gives no physical stopping measurement.
See the [operator's account and source comparison](../../docs/g1-physical-setup-2026-12-28.md#what-the-controls-mean-in-this-build).
Use the [NVIDIA motion reference](https://nvlabs.github.io/GR00T-WholeBodyControl/references/motion_reference.html)
to interpret files and the [quickstart](https://nvlabs.github.io/GR00T-WholeBodyControl/getting_started/quickstart.html)
to check current terminology. For historical behavior use the pinned source.

## Motion Lab and the SDK2 alternative

The [Motion Lab](../../tracking_lab/README.md) observer can compare a passive
29-joint reading to a reference and record 16 seconds of motion. Pause,
Resume and Stop affect a running MuJoCo session only. Pause freezes simulated
time. Stop ends tracking, simulates 1.5 seconds of damping and retains an
incomplete run without a completion score. A 90-second worker timeout includes
paused time. Closing the page cannot serve as a physical stop.

The following **SDK2 prototype was local to the lab working tree** during
this review. Its source, site mapping, generated meshes and binaries are
outside this documentation update. Its capabilities should not be inferred
from a fresh checkout of these notes.

| Component | What was built or checked | Remaining gap |
| --- | --- | --- |
| 3D shoulder preview | `tracking_lab/sdk_model/` used the 29-joint XML and 36 visual meshes. `tracking_lab/sdk_arm/` previewed either side in 0.1° increments over a displayed 0–128.9° range. The user can start from a schematic pose or freeze a copy of telemetry. | A fixed pelvis and cosmetic hands omit the rig, forces, contact and balance. The range is purely visual. |
| Observation | Opt-in read-only body data from Motion Lab, a 16 s operator demonstration recorder, graph, CSV, local history and timestamped replay of all 29 angles. | Outward change equals current minus initial roll on the left and the reverse on the right. Peak is clipped at zero for purely inward motion. Absolute peak error cannot establish holding, return or who commanded the arm. |
| Action interface | The [Unitree high-level arm client](https://github.com/unitreerobotics/unitree_sdk2/blob/main/include/unitree/robot/g1/arm/g1_arm_action_client.hpp) accepts a gesture ID or taught name. The separate [joint example](https://github.com/unitreerobotics/unitree_sdk2/blob/main/example/g1/high_level/g1_arm7_sdk_dds_example.cpp) initializes both arms and the waist. | The high-level interface has no arbitrary angle argument. An approved taught action would need a known starting pose, verified scope and matching site mapping. None was supplied. |
| Operator request | A matching action could create a single-use local ticket valid up to 90 s. A separate terminal implementation has two operator confirmations, state checks and one request with no automatic retry. | The SDK-linked client was compiled only. No physical SDK arm dispatch, verified service mapping or robot response was recorded. |

The proposed terminal checks assume fresh body, sport-mode and arm-action
state streams, a matching service API and an idle arm. Event-only or
differently encoded feedback could block them. A dispatch-record delay of
250 ms or more blocks a request in the local implementation. Cancellation
could still arrive after the final check. Browser cancellation ends
observation. A three-second RPC timeout bounds the wait for a reply.
Neither bounds the physical movement. The client implements no independent
stop. An uncertain reply needs investigation before any new attempt.

General pick-and-place would additionally need a controllable end effector,
object localization, reach planning, balance, contact and release feedback
and recovery. The observed passive gloves precluded the planned active grasp.

## Disconnected verification and known tooling issues

These checks refer to the lab working tree including local changes. The
documentation review used local files and synthetic checks. It issued no
hardware commands and ran no new motion simulations.

| Check | Result and caveat |
| --- | --- |
| Launch environment | `sh monday.sh --check` verified the archive and both entry points. About 18 GB free at review, below the planned fresh Docker budget. The optional NVIDIA Docker image was absent. The native runtime was already present. |
| System Python | In `monday/`, Ubuntu Python 3.10.12 ran 133 tests, 132 passed and the MuJoCo case skipped. The initial journal records that case passing separately under native Python. Conda 3.13.9 skipped 29 due to missing OpenCV and incompatible ROS bindings. |
| Doctor | System Python could import OpenCV and ROS. It lacked pyrealsense2, TeleImager, unitree_sdk2py, decoupled_wbc and onnxruntime. This inventory applies to that interpreter. The native, NVIDIA and system environments differ. |
| Archived evidence | `scripts/archive_camera_lab.py` verified the camera CSV and stationary JSON against retained private evidence. Independent rescoring reproduced all three [GEAR-SONIC summaries](sonic-stationary.csv). |
| Local tests at review | 10 camera, 5 tracking, 7 SONIC under native Python, 14 SDK arm server and 2 model tests passed. Two SONIC tests used the local exporter. The SDK arm and model tests also depend on local prototype files. |
| Earlier prototype checks | The development record reported 20 file-only C++ checks with SDK code excluded. Synthetic browser checks covered desktop, mobile, WebGL and software rendering. Browser launch hit a Snap glibc 2.38 dependency and the host Node 18 was too old for the test harness. Compatible packaged Node and a local headless browser enabled the checks. Mobile labels and toolbar layout were adjusted. |

The next disconnected checks are **b → 3** for stored walking replays and
**m → 1** for the synthetic camera/MCP path on the prepared native menu.
The [experiment ledger](experiment-ledger.md) explains which runs are
repeats and what still lacks independent measurement.
