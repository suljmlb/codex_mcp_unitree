# G1 attempt record · private working copy

Copy this blank form into a new private folder under the ignored
`monday/runs/` tree or the lab's approved storage. Use one ID per attempt,
including an aborted launch. Keep filled forms out of Git. Link related
attempts without overwriting evidence. Use `unknown` for missing information
and `N/A` with a reason when an item does not apply.

[Research checklist](sonic-preflight-research.md) · [Previous visit](g1-lab-day-2026-12-28.md)

## Scope and decision before the attempt

| Field | Entry |
| --- | --- |
| ID, date, UTC offset, preceding attempt, change since then | |
| Physical, observation-only, bench, simulation or replay | |
| Objective, permitted phases and explicit exclusions | |
| Trained operator, supervisor, stop operator, independent observer | |
| Device record, variant, hardware, firmware, motor and service revisions | |
| Body configuration, arms, hands, adapters, payload, faults, power and temperatures | |
| Support hardware, attachment, foot loading, sling load, floor and clearance review | |
| Initial pose, joint order, angles, rates, IMU, frame, time and source | |
| Code revisions, local changes, binary, policy, YAML, planner, gains, engine and library hashes | |
| Input owner and backend, mode, gait or clip ID, reference hash, units and expected duration | |
| Existing control owner, transfer evidence to collect, expected final owner | |
| Feedback sources, CRC, rate, gaps, timestamps, camera, clock offsets and measurement uncertainty | |
| Stop triggers, independent stop evidence, support after stop, recovery plan and assigned roles | |
| Open issues, disposition, scope of operator decision, reviewers, dates and evidence | |

Define limits before observing outcomes. Add rows for the specific task.
A recorded decision covers only the agreed attempt and equipment.

| Metric and frame | Units | Instrument or source | Expected range | Abort criterion | Observed value, uncertainty and time |
| --- | --- | --- | --- | --- | --- |
| Minimum clearance and contact | | | | | |
| Joint error, speed, effort and temperature | | | | | |
| Posture, tilt, footing and rig load | | | | | |
| Command age, feedback age and video delay | | | | | |
| Arm excursion, hold, overshoot and return | | | | | |
| Physical displacement, heading and route deviation | | | | | |
| Joint/IMU travel estimate | | | | | |
| Stop latency, time to rest and residual displacement | | | | | |

## Timeline through recovery

Keep the original trace, actual invocation, process output and synchronized
observations privately. Add separate rows for each intervention, fault,
unplanned change, receipt and visible response. Leave unobserved phases
explicitly marked. A launch can fail after ownership has changed.

| UTC and monotonic time | Phase | Operator input or request | Mode, owner and feedback | Independent observation or intervention | Evidence file and offset |
| --- | --- | --- | --- | --- | --- |
| | Baseline before launch | | | | |
| | Ownership change or abort | | | | |
| | Move toward default | | | | |
| | Wait or settle | | | | |
| | Activation if authorized | | | | |
| | Reference or planner activity | | | | |
| | Stop requested | | | | |
| | First physical response | | | | |
| | Rest verified | | | | |
| | Recovery and final ownership | | | | |

## Outcome and evidence quality

- **Furthest phase reached** — planned, launch attempted, takeover, initialization, activated, task attempted, stopped or recovered.
- **Outcome** — completed against predefined criteria, partial, aborted, failed, unobserved or unknown. State exactly which criteria were met.
- **Evidence for each claim** — operator report, independent observation, timed measurement, controller receipt, simulation or inference. Include any disagreement.
- **Interventions** — assistance, cable or rig interaction, contact, manual actions and times. Record absence only when observed.
- **Final condition** — controller owner, body support, power, motion, outstanding faults, area access and responsible operator's verification.
- **Archive** — raw state and command traces, video permissions, clock checks, missing intervals, checksums, logs and software manifest. Retain incomplete records.
- **Next decision** — unanswered questions, actual change proposed, assigned reviewer and date. Treat an uncertain dispatch or unverified owner as unresolved.
- **Public summary** — sanitized observations, counts, units, uncertainties and reference to the private attempt ID. Keep ground truth and previous trials outside participant observations.
