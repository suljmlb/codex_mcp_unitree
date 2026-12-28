# G1 experiment ledger · 28 December 2026

[Day summary](../../docs/g1-lab-day-2026-12-28.md) · [GEAR-SONIC experiments](sonic-evidence.md) · [SDK2 prototype and software checks](controller-review.md)

The physical G1 supplied head images for **10 numbered trials in 11 attempts**
and a separate six-second passive telemetry check. The Decoupled WBC records
cover **two batches of seven simulated courses** and **five stationary
simulations across three motions**. The later operator report of turning and
walking belongs to the [GEAR-SONIC v1.1 session](sonic-evidence.md). It has no
measured course score. No physical pick-and-place result was recorded.

All times are UTC. Local evidence references below are relative to
`monday/runs/`. Photos, telemetry, full logs and audit records stay local.

## Physical camera and passive state

| Time | Observation or intervention |
| --- | --- |
| 06:18 | With site approval, the team paused the onboard camera service for 90 seconds and read the D435i color stream directly over the wired link. At 640 × 480 the reader received 81 distinct images in 8.006 s (9.99 fps, longest gap 105.7 ms). Desktop preview received 176 in 18.082 s (9.68 fps, longest gap 136.4 ms). No images from these checks were saved or uploaded. |
| After the timed pause | The service resumed its existing `SIGSEGV` restart loop. The ZMQ connection was refused. The cause remained unresolved. The direct reader supplied the later frames. |
| 06:34–06:46 | The operator selected images for trials 1–9 and retried trial 2 after trial 9. Local receipt times were usable. The initial 124.45 s clock offset placed source timestamps outside the freshness window. |
| 06:45:44 | The passive SDK2 subscriber received 6,255 valid body messages and 6,255 valid secondary IMU messages in six seconds. Each stream had zero invalid messages and a longest gap of 1.6 ms. See `tracking-lab/passive-20261228T064544.json`. |
| Before trial 10 | With approval, the team disconnected the viewer, corrected the onboard clock once from 124.384 s ahead and reconnected. The follow-up offset was within 8 ms. The existing freshness check passed. Continuous synchronization remained inactive. |

### Real head RGB results

The [attempt log](camera_attempts.csv) gives capture order, revisions, labels,
timings and frame digests. The operator selected the target scene. There was
no independent image annotation. The participant saw neither the label nor
the OpenCV answer. An uncertain answer counted as a miss.

| First attempts | OpenCV | Codex | Median elapsed time |
| --- | ---: | ---: | --- |
| 1–5 · can left, right or absent | 3/5 | 5/5 | OpenCV 0.002 s, Codex 7.19 s |
| 6–9 · base inside, outside or absent | — | 4/4 | Codex 7.91 s |

OpenCV returned UNCERTAIN for trials 2 and 3, including the absent case.
For trial 7, crossing the paper edge counted as OFF. On the **repeat of
trial 2** at 06:46:12, the requested scene was LEFT. OpenCV returned UNCERTAIN
and Codex returned RIGHT. Including that attempt yields **3/6 and 5/6**
respectively. The disagreement cannot establish the actual scene.
Codex timings include CLI startup and network time. The backend model
version for each attempt was unrecorded.

**Trial 10 at 06:50:37** used a live, observation-only Codex participant.
The MCP audit recorded one `get_task` and one `observe`, with one head JPEG
matching the saved frame. Both replies disabled motion. The participant
could not verify the requested arrangement and recommended **HOLD**.
The 33.04 s include MCP and report processing. This was an integration
check with no grasp or transfer attempt.

## Disconnected checks and live Codex scope

The [Ubuntu lab record](../../docs/real_physical_test.md) starts at
`ba2e462` with native CPU build `7200476ee6c3c580`. Missing OpenCV and an
incompatible ROS extension left 29 tests skipped under Conda (104 passed).
Ubuntu Python passed 132 with one MuJoCo skip. The native interpreter passed
that test separately. The host launcher gained an Ubuntu Python fallback.
Lite scored 5/5 on replay. The retained Lite entry at 05:57:43 records a
save-only replay, so the score comes from the lab record.

The local MCP check passed the synthetic JPEG round trip and read-only checks.
A [fixed simulated transfer](../../tests/native_transfer_check.py) lifted
the can 35.3 mm, detected support before release and finished with 12.8 mm
margin and 155 clear steps. No live manipulation episode was recorded here
on 28 December. The [four earlier development sessions](../../monday/NATIVE.md)
on 27 December had a missed grasp, two stops for possible slip and one
completed simulated transfer. Guidance changed between attempts.

## Decoupled WBC simulations

### Walking courses

Both batches completed all seven courses. Every pair of saved `score.json`
files matched, including both the simulated foot positions and joint/IMU
estimates. The first batch recorded no intervention. The two batches repeat
the same cases and should be counted as seven distinct courses.

| Batch under `route-sim/` | Controller computation time, 99th percentile | Evidence |
| --- | ---: | --- |
| `20261228T055724.887534Z` | 1.169 ms | Initial lab record |
| `20261228T080725.561792Z` | 0.836 ms | Latest `native/7200476ee6c3c580/simulation.json` |

The [native check](../../monday/native_check.py) replaces its receipt on
each run. The maximum target difference was 7.15 × 10⁻⁷ rad over 100 steps.
Deliberate heartbeat loss in the 270-tick simulation latched zero navigation.
The separate local socket test detected peer loss. These checks give no
physical stopping-time measurement.

| Course | Simulated foot positions and settled heading |
| --- | --- |
| Pivot, half turn, full turn | 30.14°, 179.58°, 359.96°. Final distances from start were 0.37, 1.47 and 0.69 cm. |
| Short side step | 14.47 cm left, 1.62 cm from start after returning. |
| Sideways shuttle | 1.024 m left, 2.060 m right, 1.026 m left. Final distance was 10.59 cm. The joint/IMU estimate was 20.14 cm. |
| Quarter circle | 89.59°, one of one checkpoint. |
| Circle | Three of three checkpoints in order, 2.62 cm radial RMS error, 1.45 cm from start. |

### Stationary arm tracking

Each run lasted eight simulated seconds with 400 samples. Both feet touched
at every sample. Angular errors compare simulated joints with controller
targets. The model used proxy wrist inertia. The lab G1 had passive hands.

| Start | Motion | Arm RMSE | Body RMSE | Peak tilt | Peak ankle drift |
| --- | --- | ---: | ---: | ---: | ---: |
| 06:49:47 | Raise left | 1.5000° | 1.5886° | 1.5961° | 0.1025 mm |
| 06:49:52 | Raise right | 1.5005° | 1.6036° | 2.4765° | 0.0881 mm |
| 06:49:57 | Both forward | 1.6915° | 1.7498° | 4.7132° | 0.1003 mm |

The [three references](stationary.json) used `7075bcc`. Two additional
left raises at `7e6d5c7` matched the entire archived left score. See
`tracking-lab/20261228T065343-8362ed6f/result.json` and
`tracking-lab/20261228T065502-bc9e2b5e/result.json`.

## Offline reconstruction and verification

Both reconstructions under `reconstruction/`, `offline-awveqlkr` and
`offline-lvsfsucr`, produced ten static fixtures and three 400-sample
traces each. Each `comparison.json` records five correct synthetic OpenCV
position labels. The remaining five fixtures had no classifier scores.
All three arm comparisons had zero change at report precision in arm and
body RMSE, tilt, drift and contact. These repeats used [assumed scene
geometry](scene.json) and no live inference. They add no real camera trials.

See the [replay instructions](README.md#rebuild-offline-on-ubuntu) and
[reconstruction code](../../scripts/replay_g1_lab.py). With the original
private evidence, `/usr/bin/python3 -B scripts/archive_camera_lab.py` from
the repository root verifies the eleven attempts, frame hashes, MCP audit
and three reference traces. The additional repeats are outside that check.
