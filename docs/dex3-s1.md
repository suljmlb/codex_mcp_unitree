# S1 · Live head-only Dex3 grasp

**23 December 2026 · PASS on the single planned simulation.** Codex chose the illustrated wrap. The bottle remained at least **7.16 cm** above its starting height, with **all three right-hand digits** touching throughout the three-second scored hold. The main concern for deployment is sustained thumb effort. In an exact replay, the middle joint of the right thumb reached its simulated effort limit at every hold sample.

[Head-camera video](../runs/31b0807001312a0359296e6c544930a0/recordings/2026-12-23--Grasp-and-hold-the-upright-bottle-with-the-right-Dex3-hand--181433742309.mp4) · [Live summary](../runs/dex3-standing-grasp-pilot-20261223-181427/summary.csv) · [151-sample trace](../runs/31b0807001312a0359296e6c544930a0/grasp-trace.json) · [Verification and hashes](../runs/dex3-standing-grasp-pilot-20261223-181427/verification.json)

## What Codex saw and chose

The [protocol](../runs/dex3-standing-grasp-pilot-20261223-181427/protocol.json) used seed 519101 and GPT-6.3 Astra at high effort, with one isolated session and a 180 s limit. The simulator used the arm controller to align the open right hand before the first observation. Codex received three fixed hand illustrations and two successive live head images with 29 body angles, 14 finger angles and estimated odometry. No wrist cameras, captions or earlier trial experience were available. The actor could request one right-hand target. The simulator then requested an 8 cm upward wrist movement and scored actual bottle height and finger contact privately.

| Last head image sent to Codex, 24.76 s | Operator recording during hold, 32.56 s |
|---|---|
| ![Open hand at pre-grasp](../runs/audit/5a829d5264add2e7f1270d3d0fdcc287/827d0f4a58f69117b36b5a505ccaa6bc252c560492089870622c44badf5c9043.jpg) | ![Bottle lifted in the right hand](../runs/31b0807001312a0359296e6c544930a0/history/20261223-181428867118-1/4-head.jpg) |

The sampled height had to stay at least 5 cm above the initial level with one or more right-hand digits touching. The first and minimum lift were both 7.162 cm, the peak was 7.407 cm and the final lift was 7.329 cm. All 151 samples at 50 Hz passed. There was no failed sample, fall, simulator fault or retry. The CLI finished normally. This pilot only tested grasp selection and a short lift from an aligned start. It provides no estimate of approach, transfer or placement success.

### Right-hand angles in degrees

The [audit](../runs/audit/5a829d5264add2e7f1270d3d0fdcc287/events.jsonl), command receipt and simulator trace agree on the target. Measured values come from the final noisy encoder readings.

| Joint | Requested | Final measured |
|---|---:|---:|
| Thumb 0 | 0 | 1.203 |
| Thumb 1 | −33 | −10.766 |
| Thumb 2 | −63 | −60.206 |
| Index 0 | 10 | 7.236 |
| Index 1 | 87 | 85.411 |
| Middle 0 | 10 | 7.552 |
| Middle 1 | 87 | 85.394 |

## Was the world advancing during deliberation?

**Yes.** The simulation reached 29.98 s before closure, spanning 1,499 policy updates and 14,990 servo steps after alignment. This includes actor startup. The wall clock from MCP audit startup to dispatch was 24.86 s. Head image timestamps advanced from 19.80 to 24.76 s over 4.956 wall seconds. The recording grew from 248 to 310 frames between those observations. Image-to-telemetry skew was 80 and 40 ms. Codex submitted the latest single-use ID and dispatch followed the second observation by 5.13 wall seconds. The harness rechecked fresh imagery and readings before accepting the action. The saved video decoded to 444 frames at 640 × 360 and 12.5 fps over a 35.54 s episode.

The live log records distinct starting and dispatch position hashes, zero fingers touching at dispatch and a completed command. It does not log every wall-clock servo interval. Detailed posture and effort measurements below come from offline replay, so the run cannot certify hard real-time performance.

## Matched controls and deployment decision

The [offline controls](../runs/dex3-standing-grasp-pilot-20261223-181427/matched-controls.json) used the same isolated worker, physics, sensor noise stream, starting position hash and 1,499-step delay. Every replay matched both live sets of encoder readings and the position hash at dispatch. The wrap reproduced all 151 lift and contact samples and all seven final measured angles exactly. The additional controls are scripted comparisons on the same layout, excluded from the live trial count.

| Replayed target | Minimum lift | Minimum digits | Hold samples at a motor limit | Score |
|---|---:|---:|---:|---|
| Codex choice, identical to reference wrap | 7.16 cm | 3 | 151/151, right thumb 1 | Pass |
| [S0 gentler closure](dex3-s0.md) | 6.87 cm | 3 | 0/151 | Pass |
| Fully open | ≈0 cm | 0 | 0/151 | Fail as expected |

In the wrap replay the free pelvis, gravity, contact and all 43 actuators were enabled. All 43 commands varied during the wait, with nonzero noise variation on all 92 telemetry channels. Both feet remained grounded at all 1,777 policy samples with no applied support or walking. Before closure, the wrist moved up to 4.07 mm from its initial position and the bottle moved less than 0.002 mm. No finger touched the bottle during the wait. Peak pelvis tilt was 2.85° and maximum foot drift was 0.38 mm over the trial.

**Carry both closures into [S2](dex3-deployment-experiments.md#3-simulation-experiments-in-order).** The reference wrap commanded −0.70 Nm at thumb 1 throughout the sampled hold. The S0 closure used −0.606 to −0.594 Nm at that joint while retaining the bottle. Test longer holds on fresh layouts and track slip, dwell at the limits and release. This pilot does not validate the physical G1's camera geometry, noise model or permitted motor effort. No hardware was connected.

[Automated pilot checks](../runs/dex3-standing-grasp-pilot-20261223-181427/pilot-checks.json) · [Offline replay script](../runs/dex3-standing-grasp-pilot-20261223-181427/matched_replay.py) · [Verification script](../runs/dex3-standing-grasp-pilot-20261223-181427/verify.py) · [Harness source manifest](../runs/dex3-s0-20261222-223438/source.json)
