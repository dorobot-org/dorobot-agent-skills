# SO-101 Real-Robot Grasping — Engineering Notes

Author: 23garyd | Period: 2026-11-25 to 2026-12-04 | Phases 0–4

| Phase | Milestone | Outcome |
|---|---|---|
| 0 | System trace & AISLE SPEC baseline (10 episodes, seeds 0–9) | **Done 2026-11-25**: 10/10, mean 30.2 s; [`docs/dataflow.md`](../docs/dataflow.md) |
| 1 | Camera intrinsics, servo load, planning verbs & hand-eye calibration | **Done 2026-11-30**: accepted camera calibration (2.82 mm LOO RMS) |
| 2 | Colour baseline + VLM localization + MCP `get_object_position` | **Done 2026-12-01**: 22/22 within ±10 mm; live MCP calls working |
| 3 | Damped least-squares IK + `pick_at` planner (10 episodes in AISLE) | **Done 2026-12-02**: 10/10, 0 budget-guard violations |
| 4 | Supervised real-robot `pick_at` / `place_at` & named-object grasping | **Done 2026-12-04**: 5/5 consecutive successes + cube-into-plate demo |

Baseline commits checked out at project start (2026-11-25):
- `aisle` `34a2b5f`
- `so-arm101-dora-node` `f157493`
- `octos-robot-skills` `034600f`
- `dorobot-studio` `a573670`

---

## 1. Step 1: Phase 0 required reading

### 1.1 Reading list

| Material | Location | Status |
|---|---|---|
| Article explaining Google's approach (WeChat) | https://mp.weixin.qq.com/s/nSzgPOt7YPSa0AGk8KP9dg | **To read** (browser) |
| Google Antigravity Robotics Plugin (browse `skills/`) | https://github.com/google-deepmind/robotics-antigravity-plugin | **To read** (Phase 0 only asks for a browse) |
| Dorobot embodied agent stack (architecture overview) | `training/01-background/dorobot-agent-stack.html` (local copy) | Read |
| Gap analysis | `training/01-background/dorobot-vs-antigravity.html` | Read |
| Google skill spec vs our SPEC skill spec | `training/01-background/skill-spec-comparison.md` | Read |
| What the robot looks like after P0 | `training/01-background/p0-outcomes.md` | Read |
| dora-rs introduction | https://dora-rs.ai | **To read**: dataflow YAML, Python node API, `dora run` vs `dora up` |
| MCP concepts | https://modelcontextprotocol.io | **To read**: `tools/list`, `tools/call` |
| octos-robot-skills `README.md`, `docs/ADDING_HARDWARE.md`, `bridge/README.md`, `docs/mcp-clients.md` | `octos-robot-skills` | Read |
| so-arm101-dora-node `README.md`, `plugin.yaml` | `so-arm101-dora-node` | Read |
| AISLE `docs/physical-ai-primer.md`, `getting-started.md`, `glossary.md`, `decisions/ADR-30.md` | `aisle/docs` | Read (glossary: relevant entries only) |

### 1.2 Key points

**Division of roles** (architecture overview)
- Five roles: model (picks actions, writes code) → agent host (OctOS at runtime, Claude Code/Codex during development) → skill layer (one SPEC spec: `SKILL.md` + `octos_spec_bridge`) → dora dataflow → vendor node (real serial bus, MuJoCo, or AISLE lockstep sim).
- At runtime the model only chooses among bounded skills; writing code happens at development time. This differs from Google's "the agent writes a control program per task".
- The main selling point: **the code that is certified is the code that drives the real robot**. AISLE's lockstep SPEC integration puts the real vendor node into simulation unchanged, swapping only the clock and the transport.

**Skills and node** (octos-robot-skills, so-arm101-dora-node)
- The bridge is generic and frozen: verbs are **auto-discovered** from the node's capabilities advert and exposed as `POST /tools/<verb>` and `/mcp` tools. Adding a robot does not touch the bridge.
- Per `ADDING_HARDWARE.md`, composite actions such as `pick_at` belong with the vendor node (imperative skill pack), not in the skills repo.
- SO-101 verbs and tiers: `get_joint_state` is observe; `enable_torque`, `move_to_joint_state`, `move_to_named`, `gripper.*` are safe_motion; `robot.estop` and `so101.stop` are emergency_override.
- Verbs above the bridge's `MAX_ALLOWED_TIER` (default `safe_motion` for so-arm101) are **left out of `tools/list`**, so the model never sees them. `robot.estop` bypasses the ceiling.
- Units: joints in degrees, 0 at the calibrated middle; gripper in percent open (0 closed, 100 open).
- Call order: `get_joint_state`, then `enable_torque`, then motion. Motion verbs return only once the move has finished and settled.

**AISLE**
- Two loops: the outer (research) loop is the agent changing graphs or code **between** episodes, then validate → guard → rollout → verifier score. The inner (runtime) loop is the dataflow running within an episode, **with no agent in the path**.
- ADR-30 lockstep: the sim advances in turns. The bridge publishes observations and a `sim_turn` watermark; once every participant has processed it and declared its output counts, `turn_commit` advances physics one step. Results therefore do not depend on machine speed and replay frame by frame. The wall-clock watchdog may only abort, never advance physics. This is why one SO-101 `StagedPlan` solve (~11 s) trips the default 10 s watchdog (raised to 60 s / 75 s in the SO-101 graphs).
- Frozen set: verifier, scene, reset, expert graphs, guard, budgets, and more. Touching any of them makes a change Class C, which requires human review. **`tools/env_hash.py` is authoritative** (see 3.6).
- Perception rungs: L0 uses sim ground-truth poses; L1 estimates pose from segmentation plus depth; L2 uses RGB plus depth only. Phase 2 step 4 is about running our localization code at L1 on rendered images.
- Baseline SPEC results: `spec_so101_pick` 10/10, mean 30.2 s (expert 27.6 s); 0 guard clamps over 29806 joint commands; SPEC responses 300 ok, 9 PREEMPTED, 0 NOT_REACHED.

**Where P0 fits**: it adds "eyes" and "hands", not a better "brain". Afterwards the arm still only grasps top-down, has no force control, and needs recalibration if the camera moves.

### 1.3 Dataflow diagram

Final version: [`docs/dataflow.md`](../docs/dataflow.md), traced from the code (step 4). It has two Mermaid diagrams (runtime path MCP → bridge → node → servos; AISLE evaluation path), every topic name, and 20 numbered safety checks with file:line references.

Corrections to my first draft from reading the code:
- The node's `capabilities` advert repeats every 2 s for the first 10 s, then every 30 s (`runtime.py`), so a bridge that starts late still gets it.
- Any request resets the node's watchdog, not only `robot.heartbeat` (`node.py:215`).
- Tier checks happen twice in the bridge (at `tools/list` and again at call time) and never in the node.
- The servo write is one `sync_write` broadcast of `Goal_Position` (addr 42) per tick for all joints of the arm, not one write per servo.
- In AISLE the node writes `joint_cmd` in radians to `budget-guard`, which adds its own clamps (S17–S20); the heartbeat watchdog is off there.

---

## 2. Open questions

1. **Which skill should the real-robot `get_object_position` live in?** `skills/so101` is the moveit-arm-dora-node + MuJoCo skill (port 8768, reading `BALL_URL`), whereas the real arm uses `skills/so-arm101` (port 8773), which initially had only a `SKILL.md` and no `main`. Should `get_object_position` and `pick_at` (Phases 2–3) live in `so-arm101-dora-node`, `skills/so-arm101/`, or `skills/so101/`? (Resolved in 5.51–5.53 and 5.55: kinematics/IK/planner in `so-arm101-dora-node`, MCP skill tools in `skills/so-arm101/`.)
2. **dora versions**: the node's own `.venv` uses `dora-rs 1.1.0` for `pytest`, while the bridge venv uses `dora-rs 1.0.1` + `dora-rs-cli 1.0.1`. **Confirmed 2026-11-25:** both nodes in `so-arm101-bridge.yaml` run through `./venv-python` (the bridge venv), so there is no runtime conflict.
3. **Real-arm calibration file path**: the bridge dataflow sets `ROBOT_ID: so101-001`, so the node looks for `~/.cache/huggingface/lerobot/calibration/robots/{so_follower,so101_follower}/so101-001.json` by default (`default_calibration_path` in `config.py`). Because the calibrated file is `so_follower/so101_follower.json`, driving the real arm through the bridge dataflow requires setting `SO101_CALIBRATION=arm=<path>` explicitly.
4. **`OCTOS_SKILL_DIR`**: the dataflow hard-codes `/opt/octos-robot-skills/skills/so-arm101`. When absent, the bridge runs the MCP facade in degraded mode (`SKILL.md` not served as an MCP prompt, though tools work). **Confirmed 2026-11-25:** the dataflow's `env:` overrides the shell environment, so pointing it at a local checkout requires either editing the dataflow or symlinking `/opt/octos-robot-skills`.
5. ADR-30's "episodic edges are delayed one turn": `spec_so101_planner`'s `cmd_response` is an episodic back-edge, so after sending each waypoint the planner waits at least one extra turn to see the result. The ~2.6 s per-episode difference vs. the expert is attributed mainly to the node settling at each waypoint.

---

## 3. Upstream documentation discrepancies found during code reading

1. **octos-robot-skills `README.md`, "Known runtime gaps"**: states the bridge does not yet send heartbeats automatically, whereas `bridge/octos_spec_bridge/heartbeat.py` implements `HeartbeatRunner` (started in `__main__.py`).
2. **octos-robot-skills `README.md` robot table**: `so-arm101` status still says "hardware run pending" even though the real follower arm runs on hardware.
3. **octos-robot-skills `docs/mcp-clients.md`**: the port table lists only A2, X2, G1, Navi, D1; it omits `so-arm101` (8773) as well as `tb3`, `nav-base`, `so101`, `rebot`, and `ur5e`.
4. **octos-robot-skills `dataflows/so-arm101-bridge.yaml` comments**: lists the default calibration path as `robots/so101_follower/so101-001[_<arm>].json`, whereas the code checks `so_follower/` first and then `so101_follower/`; usage comments also show `dora up` + `dora start` rather than `dora run` (which avoids `redb` schema version mismatches).
5. **so-arm101-dora-node `plugin.yaml`**: the `SO101_BACKEND` comment mentions only "or sim" and omits `aisle`; `config` does not list `TCP_Z_FLOOR_M`.
6. **AISLE `docs/glossary.md` frozen-set table is stale**: lists 8 entries, whereas `tools/env_hash.py` (authoritative) also freezes `src/aisle/mobility/`, `graphs/eval_*.yaml`, `graphs/turn_plans/{expert,eval}_*.json`, and `src/aisle/{topics,turn_node,turns,kinematics,embodiment}.py`.
7. **ROS 2 `PYTHONPATH` conflict with pytest**: when `/opt/ros/humble/...` is on `PYTHONPATH`, plain `pytest -q` loads ROS's `launch_testing` plugin and fails at collection unless run with `env -u PYTHONPATH pytest -q`.

---

## 4. Environment setup and reproduction

### 4.1 Environment setup (done 2026-11-25)

| Component | Result |
|---|---|
| Repos | `aisle`, `octos-robot-skills`, `so-arm101-dora-node`, `dorobot-studio` cloned and synced to `upstream/main` |
| Node venv | Python 3.12.13, dora-rs/CLI 1.1.0; `env -u PYTHONPATH pytest -q` → **72 passed, 2 skipped** (plain `pytest -q` fails under ROS `PYTHONPATH`, see 3.7) |
| AISLE | `uv sync --extra cuda --locked` OK; torch 2.13.0+cu130 with CUDA, Genesis 1.2.3; `dora` resolves to the pinned `aisle-dora-runtime/bin/dora` (`dora-cli 1.0.1`); SPEC unit tests **10 passed**, verb-script tests 3 passed |
| Bridge + MCP | bridge venv has `dora-rs` + `dora-rs-cli` 1.0.1; `SO101_BACKEND=sim dora run dataflows/so-arm101-bridge.yaml` (with `env -u PYTHONPATH`); `/healthz` → `{"status":"ok"}`; `get_joint_state` over HTTP and over MCP `tools/call` returns `arms.arm.joints`; `tools/list` has 15 tools; `claude mcp add --transport http so-arm101 http://127.0.0.1:8773/mcp` connected |

Hardware: none touched. Port 8773 and `/dev/ttyACM0` were checked free before starting; the dataflow was stopped afterwards. GPU: RTX 5090, idle apart from ~1.3 GB in use by others.

To bring the bridge back for an MCP session:

```bash
cd <workspace>/octos-robot-skills
export PATH=$PWD/bridge/.venv/bin:$PATH
env -u PYTHONPATH SO101_BACKEND=sim dora run dataflows/so-arm101-bridge.yaml
```

Claude Code only loads the `so-arm101` MCP server in sessions started after it was added.

### 4.2 Reproduction results (steps 2–3)

**Step 2: one episode (2026-11-25)**

```bash
cd <workspace>/aisle
export PATH=<aisle-dora-runtime>/bin:$PATH
export AISLE_SO101_NODE_SRC=<workspace>/so-arm101-dora-node
env -u PYTHONPATH .venv/bin/harness rollout --graph graphs/spec_so101_pick.yaml \
  --embodiment so101 --episodes 1 --seeds 0 --sim-extra cuda --no-idea-gate
```

| Item | Value |
|---|---|
| Run | `runs/20261125-183422-32a17b` (local, gitignored) |
| Report | `ok: true`, `stalled: false`, **`pass1: 1.0`**, `pass8: 1.0` |
| Episode 0, seed 0 | `success`, `t_end` 23.33 s sim time, 0 retries, oracle verifier |
| Wall time | 5 min 20 s, including the first-launch Genesis kernel compile |
| Manifest | Genesis on CUDA, embodiment so101, perception L0, `post_run_audit.ok: true` |
| Hashes | graph `e3da7f08…`, env `0d649385…` |
| SPEC traffic | planner sent 1 `enable_torque` + 25 `move_to_joint_state`; node returned 25 responses, all `code "0"` |
| Safety | budget-guard `violations: {}` over 2303 `joint_cmd_safe` messages; no `NOT_REACHED` / `TRACKING_ERROR` |

Observations:
- 26 requests vs 25 responses: the last request got no response before the episode ended (the final home move is cut by the episode end / next reset). Confirmed in the 10-episode run.
- The trace folder lists every topic in the graph (`<node>__<output>.arrow`), e.g. `spec-so101-planner__cmd_request` → `spec-so101__cmd_response`, `spec-so101__joint_cmd` → `budget-guard__joint_cmd_safe`, `dora-genesis__sim_turn`, `turn-barrier__turn_commit`. Use it as the topic list for the step 4 dataflow diagram (AISLE side).
- Seed 0 alone takes 23.33 s; the full 10-episode benchmark over seeds 0–9 is needed for the mean.

**Step 3: ten episodes (2026-11-25)**

Same command with `--episodes 10 --seeds 0..9`, seeds run back to back in one launch.

| Item | Value |
|---|---|
| Run | `runs/20261125-185653-0b3b41` |
| pass@1 | **10/10** (`pass1: 1.0`) |
| mean / median `t_end` (sim) | **30.20 / 32.30 s** |
| SPEC responses | 300 `code "0"`, 9 `PREEMPTED`, 0 `NOT_REACHED` |
| Requests | 10 `enable_torque` + 300 `move_to_joint_state` |
| Joint commands through budget-guard | 29806, **0 violations** |
| Wall time | 19 min 57 s |
| Manifest | Genesis CUDA, L0, `post_run_audit.ok: true`, graph `e3da7f08…`, env `0d649385…` |

Per seed `t_end` (s): 0: 23.33 · 1: 36.30 · 2: 34.36 · 3: 32.73 · 4: 31.86 · 5: 24.56 · 6: 24.26 · 7: 34.36 · 8: 24.53 · 9: 35.76

Observations:
- **Deterministic lockstep replay.** Seed 0 gives the exact same 23.33 s as the single-episode run, as ADR-30 lockstep promises: results depend on graph, seeds and environment, not machine speed.
- **The missing response from step 2 is explained.** 310 requests vs 309 responses: 9 of the 10 final home moves are `PREEMPTED` by the next episode's reset, and the last episode's final move gets no response because the run ends. So every episode leaves its last move unfinished; it does not affect the verdict.
- Two clusters of episode length (about 24 s and 32–36 s) across seeds; worth checking against the scene layout per seed in step 4 or phase 3.

**Phase 0 done criterion "10/10 reproduced": met.**

---

## 5. Phase 1 step 1: find the cameras (2026-11-25)

Read-only: listed devices, read formats and controls, grabbed one still per camera (`ffmpeg`, 1280×720 MJPG). No camera settings changed; the arm and serial port were not touched.

`v4l2-ctl --list-devices` shows two UVC cameras on the same USB hub (`usb-0000:44:00.0`). The odd nodes (`video1`, `video3`) are metadata streams, not images.

| Role (from the image) | Device | Stable path (use this in code; `/dev/videoN` can renumber) | Model | MJPG max | Exposure |
|---|---|---|---|---|---|
| **Overhead / scene** | `/dev/video2` | `/dev/v4l/by-id/usb-DSJ-250318-J_DSJ-2062-309-video-index0` | DSJ-2062-309, USB port 1.1 | 1280×720 @ 30 fps | **manual**, `exposure_time_absolute=156`, auto white balance **off** |
| **Wrist** | `/dev/video0` | `/dev/v4l/by-id/usb-Sonix_Technology_Co.__Ltd._USB2.0_CAM1_USB2.0_CAM1-video-index0` | Sonix USB2.0_CAM1, USB port 1.2 | 1920×1080 @ 30 fps (also 1440×1080, 1280×960, 1280×720, 1024×768, 640×480) | auto (aperture priority), auto white balance on |

Why I think so:
- `video2`: wide-angle lens with strong barrel distortion, looking down at the desk from above and to the side. Two orange SO-101 arms stand upright in the middle of the frame, with a cutting mat, a laptop and a monitor around them.
- `video0`: very close and out of focus; an orange printed part (looks like a gripper jaw) fills the bottom of the frame against the white table, which is what a gripper-mounted camera sees.

Open points raised, and the answers (2026-11-25):
1. Is `video0` on the follower's wrist? **Yes, confirmed: follower wrist camera.**
2. The overhead camera was angled. **Re-mounted to look straight down.** New frame confirms a top-down view. Note: the arm bases now sit at the top edge of the frame and a monitor fills about the right third; check that the pick area is well inside the image before calibrating, because moving the camera afterwards invalidates the calibration.
3. `video2` overexposed. **Allowed to lower it.** Done, see 5.1.
4. Barrel distortion on `video2`. **Re-checked after the re-mount**, see 5.2.
5. Photos in the repo? **No.** Frames stay in the session scratchpad only.

### 5.1 Overhead exposure (changed 2026-11-25)

Swept `exposure_time_absolute` (units of 100 µs) on `video2`, 1280×720 MJPG, frame 30 after stream start, measuring the share of clipped pixels (grey ≥ 250):

| exposure | 156 (was) | 100 | 70 | 50 | 30 | **20** | 10 |
|---|---|---|---|---|---|---|---|
| mean grey | 220 | 210 | 199 | 188 | 154 | **148** | 112 |
| clipped ≥ 250 | 63.5 % | 52.5 % | 43.7 % | 37.5 % | 20.0 % | **3.2 %** | 0.0 % |

Set to **20** (2 ms): the table, keyboard, mouse and orange arm parts all show texture; the remaining 3 % clipping is mostly the monitor screen. All other controls unchanged (`auto_exposure` still manual, auto white balance still off at 4600 K, gain 1).

Caveats:
- **Not persistent.** UVC controls reset to the camera defaults (`exposure_time_absolute=156`, `auto_exposure`=aperture priority) after a replug or reboot. Whoever opens the camera (the calibration script, later the camera node) must set them on start-up, e.g. `v4l2-ctl -d <by-id path> -c auto_exposure=1 -c exposure_time_absolute=20`.
- `power_line_frequency` is set to **50 Hz**. If the room lights run on 60 Hz mains, short exposures can show flicker bands. None seen in the test frames; left unchanged.
- Re-check exposure under the real working lighting before Phase 2 colour segmentation; lighting changes will move the best value.

### 5.2 Overhead distortion (re-checked after the re-mount)

The straight monitor edge bends into a strong arc across the frame and the field of view is very wide (keyboard, laptop, both arm bases and the monitor all fit at desk distance). This is a fisheye-class lens, not mild barrel distortion. Plan for step 2: calibrate `video2` with both `cv2.calibrateCamera` + `CALIB_RATIONAL_MODEL` and `cv2.fisheye.calibrate`, keep whichever meets < 0.5 px with the lower error, and make sure calibration views put the board near the image corners (that is where the models differ). The wrist camera looks like a normal lens; start with the standard model there.

### 5.3 Checkerboard for step 2

[`docs/calibration/`](../docs/calibration/) has `make_checkerboard.py` and the generated PDFs for A4 and Letter: **10 × 7 squares (9 × 6 inner corners), 25 mm squares**, board 250 × 175 mm, landscape. Even × odd square count makes the board orientation unambiguous. Verified: OpenCV `findChessboardCorners(…, (9, 6))` finds all 54 corners on the rasterised PDF.

Printing and use: print at 100 % ("Actual size", never "Fit to page"), measure a square with a ruler and record the real size, glue the sheet flat on stiff card or foam board, matte paper if possible. Take 20–30 views per camera: tilted up to about 45°, at different distances, covering the whole image including the corners.

### 5.4 Printed board check on `video2` (2026-11-25)

Board flat on the table, one frame at 1280×720. (The exposure was found at 10, not 20: the sweep in 5.1 ended at 10 and was never set back. Reset to 20 before this check.)
- **Geometry: OK.** Print size confirmed by ruler. `findChessboardCorners((9, 6))` finds all 54 corners; `findChessboardCornersSB` finds them with `CALIB_CB_EXHAUSTIVE`. Paper lies flat, edges sharp.
- **Contrast, first print: uneven.** On one side of the board the black squares read almost as light as the white ones (dark squares 48–185 grey, white squares 191–242 at exposure 20). Cause confirmed by eye: **the printer toner ran out**, not glare.
- **Reprint (same day): good.** All black squares 37–61 grey, white squares 206–253, uniform across the board; all 54 corners found by both detectors, including `findChessboardCornersSB` with default flags. The whitest squares are close to clipping (253) at exposure 20; the capture script should check clipping on the board and step the exposure down (e.g. to 15) if needed.
- Board size in the overhead image: about 30–38 px per square, about 280 × 300 px for the whole board. Enough for corner detection; views near the image corners will matter for the fisheye fit (5.2).

### 5.5 Overhead camera intrinsics (2026-11-25) — PASS

Tool: `octos-robot-skills` branch `gary/camera-intrinsics`, `skills/so101-calibration/scripts/intrinsics.py`. Result: [`docs/calibration/camera_overhead.json`](../docs/calibration/camera_overhead.json). Calibration views are kept outside git in `calib_data/overhead/`.

**Run 1** (30 views, hand-held): standard 0.482 px, rational 0.482 px, fisheye 0.502 px, so it nominally passed. But the board corners only reached 462 px from the image centre (image edges are 649 px, corners 746 px). Undistorting the full frame showed every model folding or warping outside that radius (standard folds at ~506 px, fisheye at ~550 px). A low error inside the covered area said nothing about the edges.

**Top-up** (+14 views at the edges and corners, stricter stillness `--max-motion 0.7`): 44 views, corners reach 622 px, 4×4-cell coverage 94 %.

| model | fit error (all 44 views) | held-out error, 5-fold | held-out, corners > 450 px from centre |
|---|---|---|---|
| standard | 0.507 px | 2.213 px | 10.7 px |
| **rational (chosen)** | **0.456 px** | **0.476 px** | **0.448 px** |
| fisheye | 0.470 px | 0.503 px | 0.612 px |

Chosen: rational. fx 683.5, fy 681.6, cx 649.3, cy 344.3 (1280×720). Per-view error 0.20–0.73 px. Valid within about 620 px of the centre; the outermost image corners (beyond 620 px) have no data.

Lessons:
- Judge the model on **held-out views**, not on the fit error. The standard model fits the training views to 0.5 px but is off by ~11 px near the edges on new views.
- Check coverage by **radius from the centre**, not only by a 4×4 grid; the grid said 75 % while the outer ring was empty.
- Hand-held views with corner motion up to 1.5 px between frames had the largest errors; 0.7 px is a better stillness limit.

**USB drops.** The overhead camera disconnected twice during the top-up (kernel: `usb 5-1.1: USB disconnect` at 17:30:04; then `5-1.1` and `5-1.2` together at 17:32:32). The second time both cameras dropped at once, which points at the shared hub or its upstream cable/power rather than the camera cable. Both came back by themselves; `/dev/videoN` numbers changed (video2 → video3 → video2), the `by-id` paths kept working, and the exposure reset to the default (the script re-applies it).

### 5.6 Wrist camera intrinsics (2026-11-25) — PASS

Result: [`docs/calibration/camera_wrist.json`](../docs/calibration/camera_wrist.json). Views in `calib_data/wrist/` (not in git). Fixed focus (no focus control), auto exposure left as it was.

**USB first.** On the hub, the wrist camera failed every time it streamed: `uvcvideo 5-1.2: Non-zero status (-71)` (EPROTO) about 2 s after the stream started, then a disconnect. Together with the overhead camera's two drops (5.5), this pointed at the shared hub. **Both cameras were moved to the PC's own ports** (`usb-0000:09:00.3-1` wrist, `-2` overhead); after that, 300 frames streamed with no errors. The `by-id` paths did not change. The capture script now skips empty or corrupt frames instead of crashing (OpenCV 4.5 raises on an empty MJPEG buffer).

40 views, all usable.

| model | fit error | held-out error, 5-fold | held-out, corners > 400 px from centre |
|---|---|---|---|
| **standard (chosen)** | **0.263 px** | **0.283 px** | **0.410 px** |
| rational | 0.261 px | 0.284 px | 0.428 px |
| fisheye | 0.262 px | 0.280 px | 0.391 px |

All three are equal within noise, so the simplest model is kept: standard, k1 0.063, k2 −0.102, k3 0.029, which does not fold anywhere in the image (largest distortion 35 px at the image corner). fx 511.4, fy 505.4, cx 647.5, cy 356.4 (1280×720). Per-view error 0.11–0.43 px. A much milder lens than the overhead camera (fx 683 there is for a wider image circle; here the full undistorted view barely needs cropping).

Coverage: 69 % of 4×4 cells. The corners reached x 328–1232 and y 5–605: the gripper jaws block the bottom centre, and the board never reached the left quarter (the tray's wide border and the holding hand kept the squares to the right). The radial model is symmetric about the centre, and the right side was covered out to 585 px while the left edge is 647 px from the centre, so the left is only a short extrapolation. Recheck there if Phase 2 uses the left of the wrist image.

### 5.7 Phase 1 step 3: servo load readings (2026-11-25)

PR [dorarobotics/so-arm101-dora-node#8](https://github.com/dorarobotics/so-arm101-dora-node/pull/8), branch `gary/servo-load`. No serial port or arm used.

- `feetech.py`: `PRESENT_CURRENT = (69, 2)` added; `read_load()` decodes `PRESENT_LOAD (60, 2)` as sign-magnitude with sign bit 10 (LeRobot v0.4.3 `STS_SMS_SERIES_ENCODINGS_TABLE`), `read_current()` is unsigned.
- `get_joint_state` gains per-joint `load` (signed % of max torque) and `current_ma`; `null` on the AISLE backend (positions only).
- Simulator: 0 limp, ~2 % holding, 15 % slewing (sign = direction), torque limit when stalled. A gripper closed on an object reads its 50 % cap (set by `configure()`), the signal grasp detection needs.
- 76 passed, 2 skipped (same skips as `main`); ruff and mypy clean.
- **Open:** the scales (0.1 % per unit, 6.5 mA per unit) come from the Feetech STS3215 memory table, not from LeRobot, which reads raw values. Verify on a real servo, which needs the serial port, so ask first.
- Follow-up after merge: mention `load`/`current_ma` in `octos-robot-skills/skills/so-arm101/SKILL.md`.

PR [dorarobotics/octos-robot-skills#7](https://github.com/dorarobotics/octos-robot-skills/pull/7) (intrinsics tool): GitHub shows no workflow runs for it; fork PRs from a first-time contributor likely need a maintainer to approve the run.

### 5.8 Phase 1 step 4: dry_run (2026-11-25)

PR [dorarobotics/so-arm101-dora-node#9](https://github.com/dorarobotics/so-arm101-dora-node/pull/9) (branch `gary/dry-run`), plus the skill doc in draft PR [dorarobotics/octos-robot-skills#8](https://github.com/dorarobotics/octos-robot-skills/pull/8) (draft until node #8 and #9 merge).

- `"dry_run": true` on `move_to_joint_state` / `move_to_named`: same `check_target` + `check_tcp_floor`, same `Trajectory.plan`, immediate answer with `goal`, `duration_s`, `tcp_z_m` {start, goal, lowest, lowest_at} and `blockers`. No servo writes.
- Works while limp or estopped (lists `NOT_ENABLED` / `ESTOPPED` in `blockers`), so a real-robot move can be checked before torque is on. That fits the safety workflow: dry-run first, supervised real motion only. Refused while moving (start pose unknown). Failed checks return the same code and message as the real move.
- `check_tcp_floor` sampling moved into `lowest_tcp()`, so the reported lowest height and the floor check agree.
- 79 passed, 2 skipped; 7 new tests; mutation check (node ignores `dry_run`) fails the 4 tests that depend on it. #8 and #9 merged together locally: 83 passed, no conflicts.
- Lesson: after a mutation test, clear `__pycache__`. Same-size edits within one second keep a stale `.pyc` (Python checks source size plus whole-second mtime).

### 5.9 Review round 1 on the four PRs (2026-11-25)

Review: fix the two node PRs first, merge the skill update last; the camera PR proceeds independently.

- **node #9 → planning commands.** `dry_run` flag replaced by observe-tier `plan_joint_state` / `plan_named`. Reason: a flag on a motion verb becomes a real move on any node or path that ignores it; an unknown verb is rejected. Verified that node `main` rejects both names with 0 servo writes. Plans share the move's parsing, checks and planner; tests prove zero writes, an identical plan and identical errors. Move verbs now refuse `dry_run`. 92 passed.
- **node #8 → telemetry contract.** Per the Feetech STS table, Present_Current has **BIT15** as its sign (I had decoded it unsigned) × 6.5 mA; Present_Load is the **drive duty cycle** (BIT10 sign), an effort proxy, not torque. A failed effort read is `null` and keeps positions; a failed position read is still `HARDWARE_ERROR`. 79 passed. #8 + #9 merged locally: 99 passed.
- **skills #7 → capture and CI.** `--append` keeps `capture.json` (adds `sessions`) and refuses other settings; views numbered after the highest (no overwrite after a gap); every image write checked; all models scored on the same folds with rejection only inside training folds; CI installs `opencv-python-headless`. Real-camera results unchanged. 49 passed locally. **Waiting for a maintainer to approve the workflow** so the camera tests run in CI.
- **skills #8 (draft) → skill doc.** Documents the plan commands and corrected telemetry; the skill checks the advert for the plan commands and reports "upgrade needed" if absent, never substituting a move. Verified through the real bridge (sim) against node `main` (404 `VERB_UNKNOWN`, nothing moved) and against #8 + #9 (plans work, refusals match, nothing moved).

Lessons: a safety-relevant option should be a separate command, not a flag that an older receiver silently ignores. Check vendor register tables for every field's encoding instead of assuming from a neighbouring field. The bridge's `/tools/{verb}` body is `{"args": {...}}`. `gh pr edit` needs `read:org`; use `gh api -X PATCH repos/.../pulls/N` instead.

### 5.10 Review round 2 (2026-11-26)

Node #9 (planning commands) was merged.

- **node #8 held:** a pyserial `SerialException` on an optional current read (after all six positions were read) escaped `handle()`. `runtime.on_request` has no catch-all, so it could stop the node. Cause: `SerialException` subclasses `OSError`, not `FeetechError`. The effort handlers now catch `(FeetechError, OSError)` and return `null` for just that reading. Reproduced first with a test (3 cases failed), then fixed: 82 passed; with merged `main`, 102 passed; CI green (`7388587`). Pre-existing on `main` and noted in the PR as a possible follow-up: a transport error during a **position** read also escapes. Fix it centrally in `FeetechBus._exchange_once`.
- **skills #7:** fork-PR workflows do not trigger automatically without maintainer approval on private repos. The failing assertion with the workflow's OpenCV (4.14): the test's reference `calibrateCamera` used default criteria (30 iterations) and stopped early (0.63 vs 0.069 px). Now both use `FIT_CRITERIA` (`074c611`). Ran the CI job's steps locally on Python 3.10/3.11/3.12 + OpenCV 4.14: everything passes, repo tests 63 passed, 0 skipped. On 4.14 the wrist set loses `view_000` (board not detected): 0.260 px over 39 views, same model.

Lessons: test exception paths with the real transport's exception types, not only the protocol layer's. Pin optimiser criteria explicitly when comparing numbers across library versions.

### 5.11 Merge status (2026-11-26)

- **Merged on node `main`:** #9 planning commands (`4f96ae7`) and #8 servo effort (`6c5830e`), approved after the transport-error fix.
- **skills #7** (camera tool): follow-up done in `e9a285f` (`undistort` uses the checked `write_image()` and prints success only after it). 64 repo tests pass on Python 3.10/3.12 with OpenCV 4.14.
- **skills #8** (skill doc): marked ready for review once both node PRs merged.
- **Update:** both skills PRs merged at 05:26 UTC: #7 as `b5c468d` (including `e9a285f`) and #8 as `8f4eca1`. Main CI is green on Python 3.10/3.11/3.12 + e2e. It's the first GitHub run of the camera tests: OpenCV 4.14.0.94 installed, `test_so101_intrinsics.py` 26 passed, 0 skipped (repo-level 64 passed). **All four Phase 1 PRs are in `main`.**
- `gh pr ready` / `gh pr edit` need the `read:org` scope; the GraphQL mutation `markPullRequestReadyForReview` and `gh api -X PATCH .../pulls/N` work with `repo`.

### 5.12 Bus fix PR and Phase 1 step 5, part 1 (2026-11-26)

- **node #10** (`5fef0e1`): `FeetechBus` raises transport `OSError`s (pyserial `SerialException`) as `FeetechError` in unicast exchanges and `sync_write`, so every caller's bus-error handling applies (HARDWARE_ERROR, a safety event ending the move, the state-stream fallback). The retry wrapper re-raises the last error itself, keeping its cause. 6 new tests, all failing on `main` first; 108 passed.
- **skills #9** (`adf90eb`): Google's `so101-calibration` port, no-motion parts: `SKILL.md`, Part A `detect_marker.py`, Part C fit `handeye_fit.py` (+ hold-out, acceptance, `--camera` undistortion, `unproject`), NOTICE + Apache license. Compared against a read-only clone of Google's repo at `3dde338`; the port matches Google's code exactly (detector 40/40 scenes, fit identical).
- **Findings:**
  - Google's 6 × 9 cm grid certifies 3 mm only near itself; over the whole table about 8–9 mm mean and up to about 2 cm (synthetic, 1 px noise). `--camera` undistortion cuts that about 15–25 %. Phase 2 needs the grid over the pick area.
  - λ = 500 costs about 1 px on perfect data.
  - Frames: ours z = 0 at the mounting surface; Google's z_table ≈ −0.024 m.
- **Live overhead check, no marker:** `AMBIGUOUS`. The old USB hub's two blue LEDs (≈ (1003, 40–55) px) pass both cues. Cover them before Part A.
- Next: Part A with a real marker (person places it, torque off); then port Parts B/C (motion, through the bridge, plan first, person present).

### 5.13 Review round 1 on node #10 and skills #9 (2026-11-26)

Review held both: node #10 because stop commands could still report success after the hardware write failed; skills #9 because it could accept incomplete data and use a calibration that failed its own checks.

- **node #10** (`7137987`):
  - Arm `stop` and `robot.estop` report a failed hold or torque-off write (`HARDWARE_ERROR`, `data.failed`, event `ok: false`). The estop latch stays engaged, and an arm whose torque-off failed stays reported as powered.
  - Base: `OmniBase.stop` no longer claims the wheels stopped when a write failed. A failed stop (verb, end of a timed move, zero velocity, estop, a start that failed partway) is `HARDWARE_ERROR` and is retried every tick until it works. State and watchdog treat it as moving.
  - Tests: 8 tests with a fault-injecting port; 7 failed first. 116 passed, CI green.
- **skills #9** (`12367ed`):
  - Samples without 3D spread (one height) are refused, also inside hold-out folds.
  - Only accepted fits replace the calibration (atomic write); rejected ones go to `*.rejected.json`, and `unproject` refuses them.
  - Part A only checks "at rest, torque off" and stops otherwise (no motion instructions).
  - Capture refuses a wrong frame size; the calibration embeds the intrinsics it used (with SHA-256).
  - Tests: 8 tests, all failing first; repo 86 passed on 3.10–3.12.

Lessons: a stop path that logs and carries on is a lie to the caller; report it and retry. A validator that only checks errors on the training data can pass data that cannot determine the model; check the geometry first. A failed output must never replace a good one.

### 5.14 Review round 2 on node #10 and skills #9 (2026-11-26)

Process fix: after every round of review fixes, verify that both the fork branch **and** the PR head show the new commit (`git ls-remote origin <branch>`, `gh api .../pulls/N --jq .head.sha`) before reporting it ready.

- **node #10** (`a93f21e`):
  - A non-zero `set_velocity` is refused while a base stop is pending; a zero velocity is still accepted.
  - A failed arm hold is tracked as unconfirmed: `moving` true, `hold_confirmed` false, retried every tick, new moves and plans refused, a `hold_confirmed` event on recovery. A move ended by a bus error is covered too.
  - 120 passed, CI green.
- **skills #9** (`562b0fc`):
  - Sample resolution and pixel bounds are checked against the calibration's image size.
  - Geometry needs ≥ 8 distinct poses and a rank check on the predicted pixels (noise-independent; poses on two skew lines fail).
  - Hold-out is leave-one-pose-out.
  - Each write gets its own `mkstemp` temp file.
  - Repo tests: 93 passed on 3.10/3.11/3.12.
- **Interruption side effect:** the interrupted step had partly run (the tests were appended once); the re-run appended them again. Found by counting definitions; removed the duplicate before committing.

### 5.15 Review round 3 on skills #9 (2026-11-26)

- Blocker: fixed 0.5 mm rounding buckets split near-identical repeats at a bucket edge (4 poses with ≤ 28 µm jitter counted as 16, hold-out 0.00 px). Fix (`c8e38a1`, verified on fork and PR head): union-find grouping by shared `pose_idx` or tip distance ≤ 1 mm, transitively. 30 handeye tests; repo 96 on 3.10–3.12.
- Lesson: quantising to compare "nearly equal" values breaks at bin edges. Compare by distance (or use a real identifier) instead.

### 5.16 Phase 1 step 5, part 2: Parts B and C (2026-11-26)

Node #10 and skills #9 merged. PR [dorarobotics/octos-robot-skills#10](https://github.com/dorarobotics/octos-robot-skills/pull/10) (`a5aa486`, verified on fork and PR head).

- **Decision:** Part B is **no-touch**. The node's 5 mm TCP floor stays. The table is taken as the mounting surface (z_table = 0), verified by Google's guarded descent to 3 mm above the floor; contact on the way down → exit 2 with the measured height.
- **Scripts:** `verify_table.py` (B), `handeye_sweep.py` (C, then `handeye_fit`), `so101_route.py` (bridge client + route runner), `so101_kinematics.py` (node's chain, FK identical; LM vertical-gripper solver).
- **Safety:**
  - dry run unless `--go`;
  - start at rest with torque off;
  - the whole route checked with the node's rules first;
  - each leg `plan_joint_state` then `move_to_joint_state`;
  - any refusal, failure or Ctrl-C → `stop` and hold, no improvised recovery;
  - clean end → rest and torque off.
- **Real node, simulated servos:** B no contact (z_table 0); C all 18 poses; synthetic-camera sweep → fit accepted (0.88 px / 1.19 px hold-out / 0.9 mm).
- **Tests and checks:** 19 tests with a fake node; mutation-checked; CI steps pass locally (repo 114 + 1 skip).
- **Fixes along the way:**
  - My first DLS solver converged badly. Its Jacobian was in m/deg against a fixed damping; I switched to LM in radians.
  - Tests that ran `--go` without an output path wrote `data/stage5` into the repo root; I removed the files and the motion tests now run in a temp dir.
- **Lesson:** a surviving mutant ("move without a good plan") showed the fake node never refused a plan. Test the refusal paths explicitly.
- **Next:** Part A marker session (torque off, marker, hub LEDs covered); then supervised Parts B and C on the real arm.

### 5.17 Part A marker check on the real camera (2026-11-26) — PASS

Read-only camera checks; torque off, arm hand-held, nothing moved by software.

| attempt | result | why |
|---|---|---|
| yellow square on the camera plate's back | fail | orange surround (white 2 %); yellow matched 41 blobs, 27 passed both cues (yellow cable, warm spots); hue 24 is close to the orange parts' 11 |
| blue triangle, same place | fail | cue 1 OK; white 13 %: orange surround, and the triangle (646 px) filled the 10–32 px ring |
| white patch + blue, gripper held pointing down | fail | the plate runs along the gripper, so it is edge-on to the overhead camera when pointing down; also 3 false markers on the open laptop at the left edge |
| **blue triangle on a white patch on the wrist top, laptop closed** | **PASS** | 1 marker at (785, 57): area 410 px, solidity 0.85, white 0.855 (limit 0.35); nearest background blob 0.26 |

Saved (not in git): `calib_data/stage5/reference_overhead_marker.png`, `marker_verification.{png,json}`.

Lessons:
- The marker must face the camera **in the sweep pose** (gripper down), so it goes on a face perpendicular to the gripper axis.
- Cue 2 needs a small marker (about 1.5 cm) with white around it.
- Close the laptop or remove blue screens during calibration; the detector has no region of interest.

### 5.18 PR #10 (Parts B and C) review round 1 (2026-11-26)

Review held #10 with 5 P1 and 4 P2 findings, all from simulated-fault runs. Fixed in `17b4f72` (fork and PR head verified); each inline thread has a reply naming its test.
- **Cleanup scope:** `Session.guarded()` covers torque request → end. It catches any exception (camera `SystemExit`, `v4l2-ctl` errors, Ctrl-C, lost enable reply) and sends stop.
- **Stop confirmation:** confirmed only by an ok reply plus not moving with `hold_confirmed`. Otherwise "STOP NOT CONFIRMED … hardware e-stop".
- **Part B:** records clearance only (`status`, `clear_down_to_m`). Part C needs a known `--z-table` and a consistent `clear` Part B result before anything reaches the node.
- **Return to rest:** planned with `plan_named`.
- **Camera:** intrinsics and device/size validated with a test frame before motion.
- **Logs:** one per run, never overwritten.
- **Early end:** an early-ended sweep doesn't publish unless `--accept-partial`.
- **Checks:** 21 new tests; each of the nine fixes mutation-checked (two mutation patterns had to be re-aimed after the formatter rewrapped the code; one surviving mutant led to a same-second log-collision test). Real-node sim re-run, including a Ctrl-C mid-route confirmed as a hold.
- **Lessons:**
  - Every path that can raise after torque is requested must be inside the same cleanup.
  - A "no contact" result is a bound, not a measurement.
  - Evidence files must never be overwritten by a later run.

### 5.19 PR #10 review round 2 (2026-11-26)

Four more cases from re-review of `17b4f72`, fixed in `a5b1805` (fork and PR head verified); tests written **first** this time (12 failing).
- **Positive hold confirmation:** enable ok + stop ok + node reports torque true / not moving / hold_confirmed true. After a failed enable, torque is unknown, never a hold.
- **Part B invalidates the old result:** `in_progress` before motion, `aborted` on a stop.
- **Finite heights only:** nan, inf and strings are refused.
- **Intrinsics:** fully validated before torque and frozen next to the run log; the fit uses the frozen copy.
- **Checks:** every fix mutation-checked; two survivors at first, killed with a lost-enable-reply test and with matrices OpenCV accepts but are wrong. Real-node sim re-run, including a Ctrl-C'd Part B → `aborted` + confirmed hold.
- **Side note:** parallel local mypy runs sharing one `.mypy_cache` crashed mypy once on 3.11; run alone it passes. The bridge is untouched by this PR.
- **Lessons:**
  - Confirmation must be positive. Absence of an error, or `torque: false` reading as "not moving", isn't a hold.
  - Evidence must be invalidated when a new attempt starts, not only replaced when it succeeds.
  - Validate inputs for NaN, because NaN makes every comparison false.
  - Use the exact snapshot you validated.

### 5.20 PR #10 review round 3 (2026-11-26)

- Finding: a failed `disable_torque` (servos limp, node still says torque on) was reported as "arm holding", because the earlier enable confirmation was still set.
- Fix (verified on fork and PR head): every torque request clears the confirmation first, with a reason. Test first (failed on `a5b1805`), mutation-checked, real-node sim re-run. CI steps sequential on 3.10–3.12: 94 / 156 + 1 skip, ruff and mypy clean.
- Lesson: a confirmation is about one request. It must be invalidated by the next request that can change the same state, not just set by the first.

### 5.21 PR #10 merged (2026-11-26)

Merged at 19:46 UTC at head `43b2bbe` → `77d9fae` on `main`.
- **CI on `main`:** green on 3.10/3.11/3.12 + e2e. 3.12 log: motion tests 60 passed, 1 skipped (the FK-vs-node test, which needs the node package), 0 failed; bridge 94, repo 156 + 1 skip.
- **Phase 1 step 5 code is complete:** intrinsics, Part A, the Part B no-touch check, the Part C sweep and the fit, all in `main`.
- **Remaining for Phase 1 "done":** supervised real-arm Part B and Part C runs (dry runs first) to produce the hand-eye calibration.

### 5.22 First real-arm run, and the old hardware retired (2026-11-26)

- **What happened:** during the supervised Part B run (old arm, overhead DSJ), the arm aborted on its first leg with `NOT_REACHED`: the elbow ended 2.2° off the goal, and the settle tolerance is 2°. Then the follower's USB link dropped (hub port `5-1.3`). pyserial raised `termios.error`, which is not an `OSError`, so the node crashed with the arm powered; power was cut manually.
- **Fix:** `FeetechBus` now also maps `termios.error` to `FeetechError`. Tests first (4 fail on `main`), mutation-checked. Node PR #11.
- **New hardware:**
  - the follower arm, wrist camera and follower USB board were replaced;
  - the new follower and leader serial boards are `usb-1a86_USB_Single_Serial_*` adapters;
  - the overhead DSJ was replaced by a Logitech HD Pro Webcam C920;
  - `camera_overhead.json` (DSJ) and `camera_wrist.json` (old wrist camera) no longer apply.
- **Lesson:** "catches the serial error" must mean every exception type the transport can raise, not just the documented one.

### 5.23 C920 overhead setup (2026-11-26)

- **Framing:** the lens is 65 cm above the table, with the arm at the bottom of the image. I first misread the cutting mat's inch scale as cm and wrongly said the camera was too low; the measured height corrected that.
- **Clutter:** a blue-printed card at the image edge passed both marker cues and had to be moved. A black desk mat dropped the marker's white-surround fraction to about 0.4 (limit 0.35), so it was removed; without it the fraction is 0.86–0.91.
- **Camera settings:**
  - autofocus off, focus 40 (the sharpest of 0–80);
  - white balance 3100 K;
  - manual exposure 250 with gain 32 (gain was stuck at 255 after switching to manual; 64 clipped the white table).
- **Detector:** the marker is about twice the size Google's config expects (about 950–1500 px against `max_area_px` 900). A local config scaled ×2 (`calib_data/marker_detect_c920.json`: area 56–3600 px, white ring 20–64 px) is used; Google's file is unchanged.
- **Lens calibration:** 30 of 30 views, coverage 100 %, model `standard`, RMS 0.409 px (held-out 0.432 px, target 0.5), fx 940.8, fy 940.1, cx 640.1, cy 365.9. Saved as `calib_data/camera_overhead_c920.json`.
- **Camera quirk:** the C920 does not reliably keep exposure and gain set before the stream starts. With the same controls a frame came out at about 125, 175 or 240; set after the first frame, it is always about 176. Skill PR #11 (see 5.24).

### 5.24 New arm: Part A, B and C pass (2026-11-26)

- **New arm:** LeRobot calibration redone. The node accepted it, meaning it matches what the servos store. Measured rest fold: pan 3.9, lift −95.3, elbow 93.1, wrist_flex 70.7, roll −0.1, gripper 3.0 (`calib_data/stage5/rest_pose_newarm.json`). The elbow rest is 0.2° inside its calibrated limit, which the node allows for the rest pose.
- **Part A (C920):** 5 of 5 runs found exactly one marker, at about (657, 625).
- **Part B:**
  - Run 1 (all gains 16): elbow 2.1° short on the first leg; the arm was returned to rest.
  - Chose a stiffer servo over a looser tolerance. Run 2 (elbow gain 32): the descent ran, but shoulder_lift ended 2.1° short on the climb back.
  - Run 3 (shoulder_lift and elbow at 32): **clear down to 8.2 mm**. Sag 0.7–1.2 mm and load 8–11 % on every probe, so no contact.
  - Node PR #12 sets gain 32 on those two joints; the 2° tolerance is unchanged. The real runs used a local, unpushed branch containing both #11 and #12.
- **Part C:** `ACCEPTED` with 12 of 18 samples:

  | Check | Result | Limit |
  |---|---|---|
  | Reprojection RMSE | 5.13 px | ≤ 8 |
  | Held-out reprojection | 8.23 px | < 15 |
  | Localization | 2.29 mm | < 3 |

  The result is `calib_data/stage5/handeye_calibration_c920.json`. The 6 misses were scattered across the grid and traced to the C920 exposure quirk.
- **Camera fix:** `grab_frame` and `intrinsics.py capture` now set the controls after the first frame. Tests first (5 fail on `main`), mutation-checked, and CI mirror green on 3.10–3.12. On the real C920, 10 of 10 grabs came out at 175 with the marker found. Skill PR #11.
- **Lessons:**
  - A settle failure that repeats at the same joint on two arms is systematic (the servo gain), not hardware.
  - Measure a camera's actual state per grab (brightness); a control readback does not prove it took effect.
  - Don't claim what wasn't observed: mark unmeasured properties (such as jitter) explicitly as "not measured".

### 5.25 Skills #11 review, camera moved, Part C redone (2026-11-26)

- **Skills #11 review (Hold):**
  - (1) Frames the driver queued before the controls changed could still be returned or saved, and failed warm-up reads let an older frame through.
  - (2) A silent camera could delay the sweep's abort by minutes (30 reads × OpenCV's 10 s V4L2 wait).
  - Fixed in `24bedb2`: drain the reported buffers plus the warm-up, counting real frames only. Each read is bounded to 2 s (`OPENCV_VIDEOIO_V4L_SELECT_TIMEOUT`); the grab, or capture start-up, to 10 s.
  - 15 new tests fail on `720ac34`, every part is mutation-checked, and the CI mirror is green on 3.10–3.12.
  - A time-limit mutant first survived because the test compared against the constant itself; it is now pinned to a fixed 10 s.
- **Camera moved:** the C920 was moved, then fixed in a new position (marker at rest at (744, 665), previously (657, 625)). The first hand-eye result and that Part A are void. Part A was redone and passes 5 of 5 (`*_c920_pos2.*`).
- **Part C at the new position (supervised):**
  - 18 of 18 poses detected, so the camera fix works on real sweeps.
  - The fit was rejected narrowly with `reg_lambda` 500: 8.46 px (limit 8) and 3.36 mm (limit 3). The errors are largest at the outer grid corners (13–15 px).
  - In the earlier "accepted" 12-sample run, three of those four corners were among the misses.
  - **Cause:** the fit's Tikhonov rows pull `M[2,0..2]` to 0, an almost affine camera. Here the camera is 65 cm up with the sweep about 250 px off-centre, and the 3 cm height range changes the marker's distance by about 6 %, roughly 15 px at that offset. A marker offset rotating with pan explains little (4.27 → 3.90 px).
  - Offline refits of the same samples:

    | λ | RMSE (px) | Held-out (px) | Localization (mm) | Result |
    |---|---|---|---|---|
    | 500 | 8.46 | 11.45 | 3.36 | rejected |
    | 20 | 7.87 | 11.06 | 3.15 | rejected |
    | 5 | 5.32 | 8.39 | 2.30 | accepted |
    | 1 | 4.45 | 6.85 | 2.05 | accepted |
    | 0 | 4.41 | 6.77 | 2.04 | accepted |

    The held-out error improves as λ falls, so this is not overfitting.
  - **Selected λ = 1.** Published `calib_data/stage5/handeye_calibration_c920_pos2.json` (18 samples, λ = 1 recorded); the acceptance limits are unchanged. **This is the current hand-eye calibration.**
- **Lessons:**
  - An "accepted" fit with missing samples can hide the worst poses; look at which poses are missing.
  - A regularizer encodes a geometric assumption about the setup (here: a centred, almost affine camera); check it holds before trusting the default.
  - A camera mount that keeps moving invalidates everything downstream; lock it before Part A.

### 5.26 Node PRs merged; new wrist camera calibrated (2026-11-26)

- **Merged:** node #11 (`termios.error`) and #12 (shoulder_lift and elbow P 32); node `main` is `1997ee7`. The bridge that ran Part B and C had the same code.
- **Wrist camera hunt:**
  - The DSJ (`0c45:64ab`) first looked like the wrist camera but showed no gripper.
  - From 22:48 it disconnected 3 times in 15 s on PC port `1-2`, then went away, and a Sonix `USB2.0_CAM1` (`05a3:9230`) took its place (one `error -71` while connecting). Confirmed the disconnects were from unplugging during the swap, not a cable fault.
  - A 30 s stream of the Sonix gave 889 frames, 0 failed reads and no disconnects, and the gripper jaws are in view. No disconnect during the capture either.
  - Its picture looks soft at a distance. It has no focus control; boards at the working distance passed the sharpness check (≤ 4 px).
- **Lens calibration:**
  - Capture: auto exposure, dynamic frame rate off, auto white balance. 30 of 30 views usable, grid coverage 81 %.
  - Fit: model `standard`, RMS 0.409 px, held-out 0.424 px (target 0.5), worst view 0.715 px. fx 511.3, fy 505.9, cx 681.0, cy 366.5. Trusted radius 586 px of the 773 px image corner.
  - Saved as `calib_data/camera_wrist_sonix.json`; the old `camera_wrist.json` is kept but superseded.

### 5.27 Marker height and object unprojection (2026-11-27)

- **Measured:** the marker centre is 75 mm above the gripper tip. Google's `mount_z_offset_m` 0.098 is exactly the tip-to-wrist-roll-origin distance in the URDF (`gripper_frame_joint` z = −0.0981), so their reference point is the wrist-roll origin. We decided not to move the marker: the fit works for any rigid marker, and only the conversion needs the height.
- **Bug (mine, from the port's docs):** `M` maps tip → marker pixel, but `unproject` intersected the object's own plane. On our calibration that misplaces table points by 4–12 mm; the right plane is `z − mount_z_offset_m`. Initial estimate attributed 5–16 mm to using 0.098 instead of 0.075 m; measured, that difference is 1–4 mm, while 5–16 mm is the cost of ignoring the height offset altogether.
- **Refit offline:** `calib_data/stage5/handeye_calibration_c920_pos2_h075.json`. Same matrix and errors (λ = 1); it records 0.075. **This is the current hand-eye calibration.**
- **Skills PR #12:** `unproject` uses the recorded offset and refuses without one; Part C requires a measured `--mount-z-offset` before motion and passes it to the fit; docs updated. Tests first, mutation-checked, CI mirror green.
- **Finding:** λ = 500 biases object points by 13–18 mm even on noise-free synthetic data, because the object plane is extrapolated 8–10 cm below the sampled marker heights. λ ≤ 1 gives under 3 mm. Part C's acceptance check can't see this.
- **Cube test:** the ruler placement at "A" didn't match the base frame (it starts 38.8 mm behind the pan axis, and the measuring point was unclear). The camera put the cube at about (0.145, −0.031), right against the folded gripper, consistent with the kinematics. Proposed: supervised robot-marked ground truth for Phase 2.
- **Lessons:**
  - Check which physical point a calibration's coordinates refer to (tip vs marker) before using it for something else (objects).
  - A synthetic test that generates the marker at the tip can't catch a missing marker offset.
  - Separate "ignored" from "mis-measured" before quoting an error size.

### 5.28 Skills #11 review round 2 (2026-11-27)

- **P2:** `v4l2-ctl` calls (control writes, and the capture's readback) had no timeout; two 30 s calls held the sweep 60 s before its abort. Each call now gets only the time left before the 10 s camera deadline, and a timeout ends in the sweep's stop.
- **P3:** a negative `--warmup` cancelled the buffer drain; it's refused in `grab_frame` and both CLIs.
- **Checks:** tests first (all fail on `24bedb2`), including a mid-sweep slow control through the real `camera_locator` that must trigger the stop handler. Two tests first passed for the wrong reason (a missing image file; the readback never reached) and were tightened. Every change mutation-checked. CI mirror green. Pushed `ac6ce06`; the PR head matches.
- **Lesson:** a time limit only holds if every blocking call inside it is given the remaining time, not just the frame reads.

### 5.29 Skills #12 review round 1 (2026-11-27)

- **P1:** λ = 500 lets a sweep pass its acceptance while table points are off by several mm. The default is now 1 in the fit and Part C, validated by a simulated sweep that must locate known table points within 3 mm (500 fails it on the same samples). Part C has `--reg-lambda`.
- **P2:** an offline fit without `--mount-z-offset` silently recorded 0.098. The height now comes from the flag or the sweep log (refused if neither, or if they differ), with one range check everywhere, and its source is recorded. `unproject` refuses older files unless the measured value is confirmed.
- My earlier test "far points are inherently worse" was really testing λ = 500's bias; rewritten.
- 13 mutants each fail a test; CI mirror green. Pushed `2d0a637`; the PR head matches.
- **Current hand-eye calibration:** `calib_data/stage5/handeye_calibration_c920_pos2_h075_v2.json`. Same matrix, records `mount_z_offset_source`; the `_h075` file is refused by the new `unproject`.
- **Lesson:** an acceptance check is only as good as where it measures. Validate against the quantity the next step uses (table points), not the one the fit minimises.

### 5.30 Skills #11 and #12 merged (2026-11-27)

- **#11** (camera settings after the stream starts, buffer drain, time limits) merged at `ac6ce06` → `74553b1` on `main`.
- **#12** (marker height, `reg_lambda` default 1) was rebased onto `main` after #11, lint findings fixed in `4ee9282`, and merged → `b9fb8bb`. CI on `main` is green for both.
- **What his lint commit fixed** (my local check missed it; CI lints only `bridge/`):
  - a test line over 100 characters, left by a regex insertion into a `# fmt: skip` line (E501);
  - unused unpacked `code` results (RUF059);
  - a non-raw regex in `pytest.raises(match=...)` (RUF043);
  - a "PR #12 review" comment header, renamed to describe the content.
- **From now on:** `ruff check --isolated --line-length 100 --select E501,F841,RUF skills/so101-calibration/scripts tests` before each push; no review-round names in code comments.
- **Next:** Phase 2 baseline (object localization with `unproject`), and supervised robot-marked ground truth.

### 5.31 Phase 2 step 1: baseline localization (2026-11-27)

- **New skill `so101-localization`**, `scripts/locate_object.py`: HSV colour segmentation (presets or `--hsv`), optional `--exclude` pixel polygons, minimum blob area. The blob centroid is unprojected at half the object's height through the accepted calibration. Exit 0 only for exactly one object.
- `unproject`'s checks moved into `handeye_fit.load_object_calibration()`, shared with the locator.
- **Tests:** synthetic distorted camera, a calibration fitted from a simulated sweep (marker 75 mm), cubes rendered at known points, found within 3 mm. The undistortion mutant first survived because the synthetic lens was too mild; now strong, like the DSJ. Mutation-checked; CI mirror green; the stricter lint caught 4 issues before the push.
- **Real C920:** an orange cube beside the orange arm (arm excluded): 5 of 5 runs at (0.1447, −0.0508) m, pixel steady to ~0.1 px. Without the exclusion, the arm's parts are two extra blobs. Accuracy is still unmeasured.
- **PR:** skills #13, head `797045a` (matches).
- **Next:** supervised robot-marked ground truth (the arm's tip marks known table points; dry run first) and a cube target.

### 5.32 Black cube (2026-11-27)

- The cube is now black. Measured V: cube ~45, table ~174, the arm's shadow ≥ 83; the monitor and tablet are 15–28.
- **New:** a `black` preset (V ≤ 70) and `--include` polygons (search only on the table); `--exclude` still removes the arm's black servos.
- Tests first, mutation-checked, CI mirror 231 passed.
- **Real C920:** 5 of 5 runs at (0.1458, −0.0431) m.
- Pushed to skills #13, head `caa3046` (matches). The table and arm polygons for this camera position are in `calib_data/localization_areas_c920_pos2.json`.

### 5.33 Ground truth by marking table points (2026-11-27)

- **New:** `so101-calibration/scripts/mark_table_points.py` (skills #14, head `d15db4c`). The gripper tip, pointing down, holds 10 mm above each point; the measured tip (FK of the read-back joints) is the ground truth. Same safety pattern as Parts B and C.
- **No timer moves the arm:** it waits for a confirm file the person (or I, when told "marked") creates. A timeout stops it with the arm holding; a leftover file is removed at the start.
- **Tests first;** every rule mutation-checked.
  - Three mutants first made tests hang: the tests now fail fast.
  - One assertion was swallowed by the stop handler: the test now checks the abort reason.
  - A "perfect arm" fake couldn't tell measured from commanded: added a 1° elbow sag case.
- **Real dry run:** refused, correctly; the arm's fold was 7.9° (lift) and 6.7° (wrist) off the recorded rest pose (tolerance 5°).
- **Lesson:** a test fake that is perfect hides the difference between what was commanded and what was measured; add a fault that separates them.

### 5.34 Ground-truth check: the table error is ~65 mm (2026-11-27)

- **New rest pose:** limp, the shoulder now settles at −103°, not −95° (start check 5°). The rest pose was re-measured and saved as `calib_data/stage5/rest_pose_newarm_v2.json`; the bridge was restarted on the merged node `main`.
- **Marking run 1** (pen circles): the camera barely sees the circles, and the cube was placed beside dot 1 (against the arm), so it couldn't be compared.
- **Marking run 2** (supervised, orange stickers under the tip; `calib_data/localization/marked_points_run2.json`, frame `stickers_run2.png`):
  - The 5 stickers form the expected pattern, at the right relative scale (~15.5–16.6 px/cm).
  - The calibration places all of them **61–71 mm** off.
  - In each point's own frame the error is **radial −61…−70 mm** (toward the base), tangential 0–9 mm: it rotates with the shoulder pan.
- **Diagnosis so far:**
  - Consistent with the marker sitting ~6.5 cm radially out from the vertical line through the tip.
  - The 3×4 fit absorbs that at the sweep heights (2 mm there), so Part C's acceptance can't see it.
  - A physical camera pose (PnP with the known intrinsics) can't fit the sweep samples either: 20 px RMS, camera 0.50 m up instead of the measured 0.65 m. So the samples don't fit "marker straight above the tip".
  - A plane homography from the 5 stickers: leave-one-out 3 mm for the centre, 33–52 mm for the corners (too few points).
- **Open:** where the marker physically is relative to the jaw tips with the gripper pointing down; then either model that offset (refit from the existing sweep, validated against the stickers) or calibrate the table plane from more marked points.
- **Lesson:** a calibration's own acceptance only checks its own assumptions. An independent physical check (stickers under the tip) found a 6.5 cm error that every internal metric missed.

### 5.35 Marker position: correction and a better model (2026-11-27)

- **Correction:** earlier assumed Google's marker sat at the wrist-roll origin based on 0.098 m. Google's own Part A instruction (in our SKILL.md) is "a royal-blue triangle on the flat matte-white **wrist-camera mount plate**", which is where ours was. A photo confirmed it is on the camera plate, off the gripper axis. A spot on the side of the wrist housing (second photo) would face sideways in Part C poses, so it is not usable.
- **Model test (offline, the same 18 Part C samples):** fit the camera pose with the known intrinsics plus the marker position in the gripper frame (9 parameters, `least_squares`).
  - Sample RMS 0.81 px (3×4 fit: 4.45; marker straight above: 20).
  - Camera 0.668 m above the table (measured 0.65).
  - Marker about 86 mm forward and 86 mm above the tip.
  - Stickers now 15–20 mm off (was 61–71).
- **The remaining error is radial +14…+19 mm** (tangential ±7). Either the camera model is still off, or the kinematic tip is ~15 mm short of the physical jaw tip (e.g. the gripper not quite vertical, a wrist-flex zero offset ~8°).
- **Decisive check:** a ruler from the shoulder-pan axis to stickers 3 and 4. The kinematics says 188/176 mm; the camera says 206/193 mm.
- **Lessons:**
  - Check a claim against the source text before acting on it (I inferred the marker position from a number).
  - A model with physical parameters (known lens, camera pose, marker offset) both fits better and gives numbers you can check (the camera height).

### 5.36 Marker back on the camera plate; Part C pos3; fit-camera (2026-11-27)

- **Marker placement trials:** the gripper's side, top, front and back faces stand vertical when it points down, or are hidden by the plate from above. The overhead camera saw none of them. The triangle went back on the camera plate's inner end: detected 3/3 in a hand-held Part C pose, but hidden at rest.
- **Camera re-aimed** so the marker is visible at rest (Part A 3/3). The base pan settled 5.1° off the rest pose, so a new rest pose was saved (`rest_pose_newarm_v3.json`) and the bridge restarted.
- **Part C pos3** (supervised): 16/18 poses. The 3×4 fit passes its own checks (2.97 px), which no longer counts as proof.
- **Physical measurements:** marker ~90 mm above and 35 mm in front of the tip; camera lens 0.635 m.
- **`fit-camera`** (new, skills #15, stacked on #13): camera pose plus marker in the gripper frame, measurements as soft constraints, numpy LM.
  - Real data: camera (0.271, 0.038, 0.646) m, marker 41 mm forward / 98 mm up, 1.55 px, held-out 2.2 px, 0.81 mm.
  - Without the measurements: 159 mm / 0.712 m (depth ambiguity of two sweep heights).
  - Saved as `calib_data/stage5/handeye_camera_c920_pos3.json`.
- **Tests first;** every rule mutation-checked. Two survivors (height prior, held-out value) got new tests. CI mirror 249 passed.
- **The stickers were removed** before the pos3 sweep, so the table check for this camera position is still to do: re-mark, then compare.

### 5.37 Table check at camera position 3 (2026-11-27)

- **Refit with refined physical measurements** (camera 0.646 m, the lens being behind the glass; marker 36 mm forward, ~90 mm up): camera at 0.650 m, marker 41 mm forward / 101 mm up, 1.54 px. Table positions move ≤ 1.1 mm against the first refit. Saved as `calib_data/stage5/handeye_camera_c920_pos3_v2.json`.
- **Marking run 3** (supervised, orange stickers; `calib_data/localization/marked_points_pos3.json`, frame `stickers_pos3.png`). The rest pose needed two hand adjustments first (the shoulder sat 7° high).
- **Sticker vs measured tip at table height:**

  | Calibration | Errors | Note |
  |---|---|---|
  | camera model (`fit-camera`) | **9–11 mm** (RMS 10.0) | |
  | Google's 3×4 fit | 32–35 mm (RMS 33.3) | its own acceptance passed |

- **The remaining ~10 mm** is mostly radial (+6…+9 mm away from the pan axis), the same sign as the earlier 15 mm. A constant xy or radial correction, fitted on 4 stickers and tested on the 5th, leaves 1–11 mm, so 5 points (one partly hidden) can't fix a correction reliably.
- **Open:** more marked points (9–12) to fit and validate a table-level correction, or find the cause. One candidate: the kinematic tip vs the physical jaw tip, e.g. a wrist-flex zero offset that leaves the gripper slightly off vertical.

### 5.38 Review of skills #13, #14, #15 (2026-11-27)

- **#14 (`e5e7e59`, marking):**
  - The confirm file may not alias `--out` or `--table`.
  - Each hold deletes earlier files and prints a fresh token; only that token confirms.
  - No prompt until the node confirms a settled hold and the measured tip is 5+ mm above the table and within 4 mm of the hover height.
  - Marks are recorded only after confirmation (the waiting hold is `pending`); the timeout must be finite and ≤ 3600 s.
- **#13 (`5bea8b4`, locator):**
  - Include areas form a real union (`fillPoly` on a list leaves overlaps out).
  - The table height is never assumed (`--z-table` if the calibration has none).
  - With `--device` the camera must be the calibrated one: recorded in the calibration, or in older files via the unchanged intrinsics snapshot.
- **#15 (`a4104b2`, rebased onto #13, camera model):**
  - Geometry check first; held-out error by pose.
  - 2σ table uncertainty from the fit covariance must be ≤ 3 mm; physical plausibility check.
  - Camera height measured above the table (`--z-table` required).
- **The real pos3 fit is now rejected:** table uncertainty 6.65 mm (13.5 without measurements), consistent with the 9–11 mm sticker errors. Next: more depth information (a wider height range, or table points in the fit).
- **Testing lessons:**
  - A test that compares effect sizes can be blind (held-out by pose vs by sample on a low-capacity model); test the mechanism directly instead.
  - A refusal must be checked for "nothing written", not only for "not accepted".
  - Checks inside the motion loop that miss can make tests hang; make them fail fast.
- **Merge order:** #13 and #14 independently; #15 after #13, keeping both doc sections when resolving its conflict with #14.

### 5.39 Review round 2 of skills #13, #14, #15 (2026-11-27)

Review held all three again: #13 could verify the wrong camera, #14 could accept a mark after the arm drifted, and #15 could accept a fit with an understated table uncertainty. All fixed, tests first, mutation-checked, and CI mirror green on 3.10–3.12:
- **#14 (`39ef106`):**
  - The hold is re-read at every confirmation poll and again when the token arrives. A lost hold, a tip drift over 2 mm, or a tip within 5 mm of the table invalidates the mark (`pending.invalid`) and stops the run.
  - The deadline is checked before reading the token.
  - `Session.guarded` reports the stop result even if `on_abort` fails to write. This is in `so101_route.py`, so Parts B and C benefit too.
- **#13 (`45dbefa`):**
  - `fit` refuses intrinsics whose hash or device differs from the sweep log's start event, and records `sweep_camera`.
  - The locator verifies a live camera only against `sweep_camera`; older files are verified through their sweep log with the same hash.
- **#15 (`143b86a`, rebased onto `45dbefa`):**
  - Covariance: pixel rows are weighted by the pixel noise, the priors keep their own sigmas, and an un-truncated SVD of the column-scaled Jacobian reports an unresolved direction as `null`.
  - `unproject` refuses a non-finite height and a plane behind the camera.
  - `fit-camera` gets the same intrinsics check.
- **Key finding:** with the gripper vertical at every pose, marker-up and camera-z are **exactly** degenerate. The weakest SVD direction is exactly that pair. So a wider sweep height range does **not** help, which corrects 5.38. Only a measurement with an honest sigma, or table points, resolves it.
- **Synthetic numbers:**
  - Before the fix, a camera-height prior 3 cm off was accepted at 1.9 mm with a 6.2 mm miss.
  - Now every wrong-prior case is rejected, or its actual error is within the reported 2σ.
  - Measurements trusted to 10 mm cannot pass 3 mm; trusted to 3 mm they can.
- **Real pos3:** still rejected, now at 6.35 mm (5.18 mm with 5 mm sigma). The stickers were 9–11 mm off, above that, so there is another error source (FK tip vs the physical jaw tip?).
- **Next:** once #14 records reliably, use some marked table points as constraints in the fit and keep others across the workspace for validation. An offline prototype with the 5 pos3 stickers in the fit: in-sample 0.2–5 mm; leave-one-out RMS 4.7 mm (5 points are too few).
- **Lessons:**
  - A covariance scaled by the pixel residual variance also shrinks the priors' sigmas.
  - The pseudoinverse hides a direction instead of flagging it.
  - A check that runs once before a wait says nothing about the state at the end of the wait.

### 5.40 Review round 3 of skills #13, #14, #15 (2026-11-27)

Review held all three again, one issue each. All fixed, tests first, mutation-checked, and CI mirror green on 3.10–3.12:
- **#13 (`4558ae7`):**
  - A fit without `--camera` of a sweep that recorded its intrinsics is refused, and the error names the snapshot.
  - `calibration_device` also requires the calibration's intrinsics hash to equal `sweep_camera`'s.
- **#14 (`f8405ef`):** the deadline is judged after the read completes, and again after the final hold check.
- **#15 (`d45e20c`, rebased onto `4558ae7`):**
  - The fit reweights pixels to a fixed point (pixel sigma = residual noise, 2–3 passes), so the solver and the uncertainty use one objective; `pixel_sigma_px` is recorded.
  - The 3×4 in-front check is relative to `M[2,3]`, so a matrix at any scale or sign works.
- **Real pos3:** 6.35 mm (5.17 mm with 5 mm sigma), pixel sigma 1.30 px; still rejected. On the synthetic arm with 1.5 px noise, even ±3 mm measurements give about 5 mm. So table points in the fit are needed.
- **Lessons:**
  - Check a time limit at the moment the decision is made, after the slow step, not before it.
  - A covariance is only valid for the objective that was actually minimized.
  - A projective matrix's sign is arbitrary, so never test the sign of a projective depth on its own.

### 5.41 Review round 4: #13 ready; #14, #15 fixed (2026-11-27)

Review update: #13 (`4558ae7`) is ready to merge. Fixed, tests first, mutation-checked, CI mirror green on 3.10–3.12:
- **#14 (`685bb40`):** a named pipe at the confirm path blocked `open()` and stalled the hold watch. Now:
  - the file is opened `O_NONBLOCK`, only a regular file counts (`fstat`), and at most 256 bytes are read;
  - the deadline is checked before and after the read, and after the final hold check;
  - the pipe tests run in a daemon thread with a 10 s guard, so a regression can't hang the suite.
- **#15 (`ae3efe7`):** the round-3 relative depth check still rejected accurate legacy 3×4 points. Changing `M[2,2]` and `M[2,3]` together keeps the table mapping but flips the base's depth sign. Now:
  - no depth check on the 3×4 model, which is no physical camera;
  - the forward-ray check stays on the camera model, and a non-finite height is refused for both.
- **Lessons:**
  - A non-blocking open plus a file-type check is the only safe way to poll a path someone else controls.
  - Don't invent physical checks for a model that isn't physical: a regularized 3×4 matrix has no "front".
  - Test-time guards (a daemon thread with a join timeout) keep a blocking regression from hanging CI.

### 5.42 Review round 5: #13, #15 ready; #14 fixed (2026-11-27)

Review update: #13 (`4558ae7`) and #15 (`ae3efe7`) are ready to merge. #14 (`afea59a`):
- **Deadline:** checked before every hold check, after it, and after the file read. A poll waking past the deadline goes straight to the stop; before, a 0.1 s limit took 40 s in fault simulation.
- **File size:** the confirm file is read up to 257 bytes, and over 256 never confirms, so a token prefix can't pass for the whole file.
- **Checks:** tests first; 6 mutants, all caught; CI mirror green on 3.10–3.12.
- **Lesson:** every blocking step in a timed loop needs the deadline checked on both sides. A bounded read must also prove the file was not truncated.
- **Merged (2026-11-28):**
  - #13 → `ca0b7b1`;
  - #14 → `053c069`;
  - #15 → `24231ce`, rebased onto main with both doc sections kept.
  - `upstream/main` passes 333 tests (1 skipped).

### 5.43 Table points in fit-camera (2026-11-28)

Branch `gary/handeye-table-points` from main `24231ce`, commit `0478571` (local, not pushed yet):
- **Feature:** `fit-camera --table-points FILE`, where each point has a role.
  - `fit`: the sticker ray must meet the table at the FK tip, sigma `--table-sigma` 2 mm.
  - `check`: held out, at least 2, RMS ≤ 3 mm.
  - Table points involve no marker, so they fix the marker/camera height trade-off.
- **Tests:** written first; 9 mutants, all caught after strengthening the lens test with a wide-angle lens; CI mirror green on 3.10–3.12 (347 passed).
- **Real pos3** (5 stickers; fit 1, 3, 5; check 2, 4):
  - table uncertainty 2.56 mm (passes), but the checks miss by **3.61 mm RMS** → rejected;
  - the pixel sigma rises from 1.30 to 1.69 px, and the fit points still miss by 2–7 mm, so the sweep and the marks disagree;
  - after the fit the residuals are mostly tangential, with an angular error from about +2° at pan −9° to −1.8° at pan +31°. Possibly a shoulder-pan calibration scale error, or sticker placement; 5 points can't tell.
- **Lesson:** a misspecified model still reports a small covariance, so held-out check points are the only honest test.
- **Next:** a 9–12 point marking run spread across pan angles and radii; dry run first, then supervised on the arm.

### 5.44 Camera moved (pos4); Part C and 12-point marking run (2026-11-28)

- **The camera moved** before the marking run: the scene shifted about 20 px. Every pos3 camera result is void. The lens intrinsics (fixed focus 40) and the old stickers' robot positions are still valid.
- **Part C at pos4:** `handeye_sweep_20261128T065349Z.jsonl`, 14 of 18 poses. The misses are 4, 9, 10, 15, the far-right column at y = −0.07.
- **Marking run:** all 12 points confirmed with per-hold tokens and no drift aborts (`marked_points_pos4_12.json`, log `mark_pos4_12.log`).
  - After-photo: `stickers_after_12pt.png` (before: `stickers_before_12pt.png`).
  - N2 and N6 are hidden under the wrist plate at rest, and O2 is partly hidden (left out). N3 and O5 touch (split by k-means). N1 is in the cable's shadow (looser threshold).
  - 14 usable points: `table_points_pos4.json`, 9 fit and 5 check.
- **fit-camera with table points: rejected.** Check RMS 5.95 mm, pixel sigma 3.38 px, table uncertainty 1.76 mm (passes).
- **Diagnosis:**
  - The table points alone agree with each other: a homography gives 2.5 mm RMS leave-one-out, and a camera pose from them alone 2.3 mm. That is about sticker-placement noise.
  - But the camera from the table points alone is physically wrong, at (−0.07, −0.04, 0.52), because the patch is too small and too face-on. So the sweep's 3D information is needed.
  - The sweep misses grow with reach: far poses appear nearer the base, the same as the far table points.
  - Adding joint offsets to the combined fit: wrist_flex **−5.0°**, elbow −2.1°, lift +0.2°. Sweep 2.65 → 1.82 px, fit points ≤ 2.2 mm, check RMS 6.2 → 3.7 mm. A base-rotation scale is not identifiable (its sign flips).
  - A wrist_flex error of −5° means the gripper is not vertical when FK says it is: about 9 mm at a ~10 cm gripper. That matches the ~10 mm table errors seen since pos3.
- **Next:** check physically whether the gripper is vertical at a hold. If it isn't, fix the follower's wrist_flex (and elbow) calibration rather than absorbing it in the camera fit, then refit. The stickers stay on the table and the camera must not move.

### 5.45 17 points, joint offsets in fit-camera (2026-11-28)

- **The vertical check by photo was inconclusive.** The fixed jaw is an asymmetric claw and the views were oblique. The front view shows no left/right lean.
- **Reveal hold:** the arm held aside at (0.10, +0.15, 0.05) and the overhead photo `stickers_revealed_pos4.png` showed all 17 stickers. They are matched by prediction plus a homography, with residuals of 1–6 px. File: `table_points_pos4_17.json`, 11 fit and 6 check (N2, N4, N7, N9, N12, O3), with `q_meas_deg`.
- **Offline leave-one-out over 17 points** (sweep + table):
  - no joint corrections: 5.66 mm RMS;
  - pitch offsets: **2.83 mm**;
  - plus a pan scale: 2.87 mm, and the scale is unstable.
- **New `fit-camera --fit-joint-offsets`** (commit `504565d`, local): offsets on shoulder_lift, elbow_flex and wrist_flex, with a `--joint-sigma` prior. Tests first; 7 mutants, all caught; CI mirror green on 3.10–3.12 (355 passed).
- **Real pos4, 11 fit / 6 check:**
  - plain: check 5.42 mm → rejected;
  - with offsets: check **3.41 mm** and table uncertainty 5.63 mm → rejected;
  - offsets: wrist_flex −4.9, elbow −2.4, lift +0.3°, consistent with the earlier fits (−5.0/−2.1, −4.0/−3.8);
  - near and mid checks miss by 1–2 mm, far and edge checks by 4–5 mm.
- **Next:** correct the follower's calibration by these offsets (keeping a backup; the rest pose and limits are in degrees too), then a new sweep and refit without offsets, using the same stickers.

### 5.46 Follower joint calibration corrected; refit (2026-11-28)

- **Option A:** shift the follower's wrist_flex and elbow_flex zero by the fitted offsets.
  - Original file untouched in `~/.cache`; backup at `calib_data/follower_calibration/so101_follower_backup_20261128.json`.
  - New file `so101_follower_jointfix_v1.json`: wrist_flex range +56 ticks (−4.923°), elbow_flex range +27 ticks (−2.374°).
  - Written to the servo EEPROM once with `SO101_WRITE_CALIBRATION=1` (torque off, no motion). Normal starts verify it.
  - Readings at the same pose: elbow 92.6 → 90.2, wrist_flex 77.3 → 72.4.
  - **To revert:** start once with the backup file and `SO101_WRITE_CALIBRATION=1`.
- **Rest pose:** re-measured as v5, then v6 after the base and wrist roll were turned by hand. The bridge now runs with `so101_follower_jointfix_v1.json` + `rest_pose_newarm_v6.json`.
- **New Part C sweep:** `handeye_sweep_20261128T162055Z.jsonl`, **18/18** poses, the 3×4 fit accepted.
- **Refit without offsets** (17 stickers, joint angles converted, tips recomputed; `table_points_pos4_17_jointfix.json`):
  - pixel sigma **0.93 px** (was 2.5–3.4), table uncertainty 1.57 mm;
  - fixed split (6 checks): **3.53 mm** → still rejected;
  - residual joint offsets don't help (3.58 mm), so the pitch correction is done.
- **Noise floor:** a homography leave-one-out gives 2.34 mm, which is sticker placement plus detection. The camera fit leave-one-out over all 17 points gives **2.96 mm**, so the calibration's own error is ≈ 1.8 mm. The fixed split happens to hold out three of the hardest points (N4, N9, N12).
- **Acceptance-rule options:**
  - keep the fixed split;
  - or judge by leave-one-out over all table points, which is more data-efficient and doesn't depend on the split;
  - and/or mark more precisely, with a pen dot at the tip instead of a sticker placed by eye.

### 5.47 Accepted camera calibration with pen-dot marks (2026-11-30)

- **Acceptance rule updated:** `fit-camera` judges table points by leave-one-out over all of them (`table_loo_rmse_mm` ≤ 3 mm, at least 6 points, no fit/check roles). Commit `028ae86`, local. Tests first; 8 mutants, all caught; CI mirror green on 3.10–3.12.
- **The camera moved again:** the same 18 sweep poses as Nov 28 (joints within 0.26°) show the marker shifted (−6.8, −8.7) px with 1.3 px scatter. A new sweep was taken in the same session: `handeye_sweep_20261130T223228Z.jsonl`, 18/18.
- **Pen-dot marking:** 18 points on a 40 mm grid (`marked_points_pen.json`). At each hold, a pen dot was marked under the tip, sighting from the front and the side. Afterwards, during a hold with the arm aside, a sticker was centred on each dot (`stickers_pen_revealed.png`). All 18 matched (residual ≤ 3.6 px, next blob ≥ 50 px away): `table_points_pen.json`.
- **Result, ACCEPTED** (`calib_data/stage5/handeye_camera_c920_pos4b.json`):
  - held out over 18 points: **2.82 mm RMS**;
  - table uncertainty 1.26 mm, pixel sigma 0.89 px;
  - camera at (0.233, 0.037, 0.664) m; marker 38 forward / 97 up.
- **Caveat:** the marking floor is 1.96 mm (was 2.34 by eye), so the calibration's own error is ≈ 2.0 mm and the margin is small. The largest misses (4–4.7 mm) are in the rows nearest the base (x = 0.14 and 0.18).
- **Standing setup:** bridge with `follower_calibration/so101_follower_jointfix_v1.json` + `rest_pose_newarm_v6.json`. The camera must not be touched: any move voids this calibration (Part C + marking again).
- **Branch `gary/handeye-table-points`** (local, 4 commits): table points, joint offsets, leave-one-out acceptance, docs. Ready for PR review.

### 5.48 Phase 2 step 1 re-validated: black cube, 22 placements (2026-11-30)

- **Setup:**
  - locator `so101-localization/scripts/locate_object.py` (main `24231ce`), calibration `handeye_camera_c920_pos4b.json`, live C920 (`camera_verified` true every time);
  - search area = the table work area (x 0.11–0.30, y −0.14..+0.09 m) projected through the calibration; the folded arm excluded by a pixel polygon;
  - truth = the pen-dot stickers' FK tip positions, with the cube centred on a sticker by hand.
- **Colour threshold:** the arm's shadow (V 60–67) passed the `black` preset (V ≤ 70), so this run used `--hsv 0 0 0 179 255 50`.
  - The empty scene then gave no detections, and the black cable was tucked away.
  - The preset needs a fix or a note in a follow-up.
- **Usable stickers:** 11 of 18 (4, 5, 6, 9, 10, 13, 14, 15, 16, 17, 18). The others are under or within a cube's half-width of the folded arm, which the camera can't see past anyway.
- **One placement mislabelled:** a cube put on 15 when 14 was asked. The locator was right; the entry was dropped and re-taken.
- **Result:** 22 placements (11 × square and 45°), **22/22 within ±10 mm**. Mean 4.4 mm, RMS 4.8 mm, max 8.7 mm (sticker 14, far-right edge). Mean offset (+1.5, −1.2) mm, scatter (3.3, 2.9) mm.
  - Orientation: square RMS 5.2, 45° RMS 4.3.
  - The cube-perspective model predicts < 1 mm bias from the half-height rule.
  - Sticker 4's 7 mm is mostly the calibration's own +4.3 mm local miss there.

| Sticker | Rot | Truth (m) | Found (m) | Error (mm) |
|---|---|---|---|---|
| 4 | 0° | (0.140, -0.069) | (0.147, -0.069) | 7.0 |
| 5 | 0° | (0.180, -0.108) | (0.182, -0.111) | 4.0 |
| 6 | 0° | (0.179, -0.070) | (0.182, -0.068) | 3.3 |
| 9 | 0° | (0.179, +0.049) | (0.176, +0.053) | 4.7 |
| 10 | 0° | (0.219, +0.050) | (0.217, +0.053) | 3.4 |
| 13 | 0° | (0.218, -0.069) | (0.222, -0.072) | 4.7 |
| 14 | 0° | (0.219, -0.108) | (0.226, -0.113) | 8.7 |
| 15 | 0° | (0.258, -0.070) | (0.264, -0.073) | 6.9 |
| 16 | 0° | (0.259, -0.029) | (0.265, -0.030) | 6.1 |
| 17 | 0° | (0.258, +0.011) | (0.261, +0.011) | 2.8 |
| 18 | 0° | (0.259, +0.050) | (0.260, +0.052) | 1.6 |
| 4 | 45° | (0.140, -0.069) | (0.142, -0.071) | 2.9 |
| 5 | 45° | (0.180, -0.108) | (0.182, -0.110) | 3.2 |
| 6 | 45° | (0.179, -0.070) | (0.184, -0.069) | 4.7 |
| 9 | 45° | (0.179, +0.049) | (0.177, +0.054) | 4.9 |
| 10 | 45° | (0.219, +0.050) | (0.216, +0.052) | 3.7 |
| 13 | 45° | (0.218, -0.069) | (0.218, -0.069) | 0.9 |
| 14 | 45° | (0.219, -0.108) | (0.221, -0.115) | 7.6 |
| 15 | 45° | (0.258, -0.070) | (0.257, -0.074) | 4.7 |
| 16 | 45° | (0.259, -0.029) | (0.259, -0.033) | 4.0 |
| 17 | 45° | (0.258, +0.011) | (0.257, +0.008) | 2.5 |
| 18 | 45° | (0.259, +0.050) | (0.256, +0.048) | 4.1 |

- **Caveats:**
  - Placements were on a fixed grid, not random positions.
  - The area right next to the folded arm is not covered.
  - Only annotated images were saved (`eval_pos4b/*.png`). For step 2 (vision-model comparison) raw frames are needed.

### 5.49 Phase 2 step 2: vision models vs the colour baseline (2026-11-30)

- **Set:** 20 raw 1280×720 frames from the live C920 (`calib_data/localization/vlm/raw_p*_r*.png`, listed in `set.jsonl` with truth). The black 3 cm cube sat on 11 pen-dot stickers square and on 9 at 45°. Every method sees the identical frames.
  - A returned pixel goes through the same path as the colour locator: lens undistortion, camera ray, the plane at half the cube's height (accepted `handeye_camera_c920_pos4b.json`).
- **Code:** prototype in `calib_data/localization/vlm/code/`, not in git yet:
  - `claude_locate.py` (official `anthropic` SDK, `claude-opus-5-5`, strict JSON `{found, u, v}`, server-side refusal fallback on);
  - `deepseek_locate.py` (OpenAI-compatible API, `deepseek-chat`, served as `deepseek-flash`; it accepts images);
  - `score.py` (scores any model's answers on the set, including local Qwen-VL evaluations).
  - API keys are loaded from local key files / environment variables at run time and never committed.

| Method | Within ±10 mm | Mean (mm) | RMS (mm) | Max (mm) | No usable answer | Mean latency |
|---|---|---|---|---|---|---|
| Colour segmentation (baseline) | 20/20 | 4.3 | 4.7 | 7.0 | 0 | <0.1 s |
| Claude Opus 5.5, pixel prompt | 20/20 | 3.9 | 4.3 | 6.9 | 0 | 1.6 s |
| Claude Opus 5.5, fraction prompt | 20/20 | 4.3 | 4.6 | 7.6 | 0 | 1.9 s |
| DeepSeek (deepseek-chat), pixel prompt | 4/20 | 85.8 | 100.6 | 138.5 | 6 | 1.5 s |
| DeepSeek (deepseek-chat), fraction prompt | 14/20 | 7.0 | 8.5 | 16.8 | 0 | 1.4 s |

- **DeepSeek's coordinate frame is inconsistent:**
  - with the pixel prompt, it often reports rows scaled by 1000/720 (e.g. 579 → 804), as if the image were 1000 px tall, while its columns stay in pixels; on other frames it answers in true pixels;
  - fractions of width/height remove that, but it then misses by up to 17 mm (6 of 20 over 10 mm).
- **Claude Opus 5.5** is as accurate as the colour baseline, 20/20 within 10 mm and 4.3 mm RMS. The pixel prompt is slightly better than fractions here. It takes about 1.6 s per frame (about 1.6k input tokens, 18 output).
- **Reading:** on this easy scene (one black cube on white) the colour baseline is as good as the best model and ~20× faster. A vision model's value is for objects without a fixed colour, clutter, or a name-based request ("the red cup"); that needs harder frames to test.
- **Next:** evaluate local Qwen-VL on the same frames with `code/score.py`. Then add harder frames (distractors, other objects) and write the recommendation.

### 5.50 First end-to-end demo: find the cube and point at it (2026-11-30)

- **Script:** `calib_data/demo/find_and_point.py`, not in git.
  - `locate "<what>"`: photo → Claude Opus 5.5 (pixel, strict JSON) → accepted camera calibration → table (x, y). It checks the pixel is in the table area and not on the arm, cross-checks with the colour locator (≤ 15 mm), checks the reach margin, and dry-runs the route. It never moves the arm.
  - `point [--go]`: hovers the tip 2 cm above the object's top through `mark_table_points.py`, with the same safety as the marking runs. It holds until released, then returns to rest.
- **Live run (supervised):**
  - The first cube spot, at the far edge (r 0.271 m), was refused by the route check before moving: wrist_flex within 5° of its limit at the 65 mm travel height. **My error:** I had dry-run the previous location, not this one.
  - That spot was borderline: refused vs accepted on 0.2 mm of location noise. So `locate` now dry-runs every new location and requires 3° beyond the node's 5° margin (at r ≈ 0.25 m there is 4°, at 0.24 m 7°).
  - Second spot (0.183, −0.075): Claude 1.8 s, colour agreement 0.6 mm, the arm held with its tip at (0.183, −0.074) m, 49 mm up, then returned to rest. Torque off.
- **Demo limits:**
  - pointing only, no grasp (Phases 3–4);
  - a comfortable reach of about 0.25 m from the base with the gripper vertical at 65 mm travel height;
  - not next to the folded arm;
  - the camera must not move.

### 5.51 Phase 2 step 3: real `get_object_position` (2026-11-30)

- **PR #17** (`gary/so101-real-object-position`): `skills/so101/main get_object_position` with `OBJECT_SOURCE=camera`:
  - the live calibrated C920 → so101-localization's `locate_object.py` → (x, y) in the simulation's answer format;
  - the config is a JSON file (`SO101_OBJECT_CAMERA`); none or several objects → `ERROR:`;
  - it runs before the MuJoCo skill pack is imported, so it works on the real robot;
  - the default `sim` source (`BALL_URL`) is unchanged.
- **Real arm:** `x=0.203, y=-0.089` in 1.8 s (config `calib_data/demo/object_camera_pos4b.json`).
- **Checks:** tests first, 12 tests; 6 mutants, all caught; CI mirror green on 3.10–3.12 (345 passed).
- **Context:** per the gap analysis, P0 = one MCP session: an agent calls `get_object_position` → `pick_at` → `place_at` through octos_spec_bridge, sim first, then real, on video. The calibration and localization gaps are closed; still open:
  - this PR's merge;
  - MCP access from Claude Code (the configured `so-arm101` MCP server doesn't connect);
  - the AISLE perception counterpart;
  - Phase 3 (`pick_at`);
  - Phase 4.

### 5.52 MCP: Claude Code calls the camera-backed tool (2026-12-01)

- **The `so-arm101` MCP server** (`http://127.0.0.1:8773/mcp`) reconnected once the bridge started, and `get_joint_state` passes over MCP (read-only).
- **Gap:** the bridge's `/mcp` served only node verbs; skill tools (`manifest.json` + `main`) ran only under OctOS. Decision: have the bridge serve skill tools directly.
- **PR #18** (`gary/bridge-mcp-skill-tools`, `7058e26`):
  - the MCP facade serves `OCTOS_SKILL_DIR`'s manifest tools with the octos contract;
  - tier-gated (tool tier → the skill's `required_safety_tier` → fail-closed `full_actuation`), verbs win clashes;
  - awaited subprocess (no deadlock when `main` calls the bridge back); on timeout SIGINT, then SIGKILL.
  - Checks: 16 tests, 10 mutants all caught, CI mirror green.
- **Live:** with a temporary skill folder (`calib_data/demo/mcp_skill`, `main` = #17's camera `main`) and a dataflow copy (`calib_data/demo/so-arm101-bridge-mcp.yaml`), **Claude Code called `get_object_position` over MCP → `x=0.203, y=-0.089`**.
- **Findings (in the PR):**
  - the dataflow's `OCTOS_SKILL_DIR` YAML value overrides the shell env, contrary to its comment;
  - its `/opt` default is missing here, hence the degraded mode;
  - a skill `main` needs an interpreter with OpenCV (the bridge venv has none).
- **Bridge now running:** `calib_data/demo/so-arm101-bridge-mcp.yaml` + jointfix calibration + rest v6 + camera env.
- **Next:** `skills/so-arm101` `manifest.json` + `main` (`get_object_position` + a safe `point_at`), then Phase 3.

### 5.53 so-arm101 skill tools: get_object_position + point_at (2026-12-01)

- **PR #19** (`gary/so-arm101-skill-tools`, `bc7a114`, stacked on #17):
  - `skills/so-arm101` `manifest.json` + `main`: `get_object_position` (observe) via the shared `so101-localization/scripts/object_position.py` (moved from #17), and `point_at` (safe_motion) via the new `so101-calibration/scripts/point_at.py`.
  - `point_at` = mark_table_points' supervised route plus a 3° reach margin, a watched hold (dwell ≤ 10 s), then rest with torque off.
  - **A `go` needs a matching dry run** (same target ±1 mm, ≤ 10 min old, one per go).
  - `SO101_SKILL_PYTHON` re-exec.
  - Checks: 29 tests, 19 mutants all caught, CI mirror green.
- **Live (no motion), through MCP:** local branch `local/demo-integration` (#17 + #18 + #19, not pushed) + bridge `OCTOS_SKILL_DIR=skills/so-arm101`. Claude Code: `get_object_position` → `x=0.204, y=-0.089`; `point_at` dry run → route with the hold at (0.204, −0.089, 0.050).
- **Bridge now:** `calib_data/demo/so-arm101-bridge-mcp.yaml` with `SO101_SKILL_PYTHON=/usr/bin/python3`, `SO101_OBJECT_CAMERA`, `SO101_Z_TABLE=0`, `SO101_TABLE`, jointfix calibration, rest v6.
- **Supervised agent demo done, all through MCP from Claude Code:**
  - `get_object_position` → `x=0.203, y=-0.089`;
  - `point_at` dry run → route;
  - `point_at` go → "the tip held at (0.203, −0.087) m, 48 mm above the table; back at rest, torque off";
  - `get_joint_state` confirms rest, torque off, not estopped.
- **Next:** Phase 3 `pick_at` (IK in the node, AISLE 10/10), then Phase 4.

### 5.54 Phase 3 step 1: IK in the node (2026-12-01)

- **so-arm101-dora-node PR #13** (`gary/ik-dls`, `cce2b90`):
  - `kinematics.tcp_transform` and `solve_ik`: damped least squares on pan/lift/elbow/wrist_flex, numeric Jacobian, pure Python;
  - wrist_roll is kept, bounds are clamped;
  - `down=True` = the gripper straight down, using all three z-axis components;
  - `IKError` instead of a near miss.
- **Criterion met:** 200 random poses → FK → IK → FK within 1 mm.
- **Checks:** 17 tests, 7 mutants all caught; local CI mirror green on 3.10–3.12, 141 passed.
- **Finding:** my first "down" test targets were unreachable (they need wrist_flex 121° / 113° against the 101.9° limit). The solver was right to raise; they are now must-raise cases.
- **Next:** Phase 3 step 2, `pick_at` (approach 10 cm above → descend → close → lift, every move dry-run first) and the AISLE planner variant, 10 episodes on seeds 0–9.

### 5.55 Phase 3 steps 2–3: pick_at, 10/10 in AISLE (2026-12-01)

- **IK generalised** (node PR #13, now `1d54cfb`): `solve_ik(..., approach=(x, y, z), free_yaw=True)`.
  - `approach` points the gripper along any direction (`down` = `(0, 0, -1)`);
  - `free_yaw` keeps only its elevation: with the position fixed, four joints cannot also turn the gripper sideways. AISLE's planner does the same (`ik_free_yaw`).
  - 35 tests, 13 mutants all caught.
- **`pick_at` planner** (node PR #14, `gary/pick-at`, stacked on #13): `so_arm101_node/pick.py`, `plan_pick` / `plan_place` → waypoints for AISLE's `StagedPlan` stages. Nothing moves; each waypoint is dry-run with `plan_joint_state`, then sent.
  - One planner for both approaches: front (AISLE shelf, horizontal, `free_yaw`) and top (real table, tilted down ~60°, `free_yaw`).
  - On the 10 AISLE baseline grasps the grasp joints match the SPEC planner's within 0.1°, wrist roll included (92.8° / −87.2°); planning takes <0.2 s vs ~11 s for `StagedPlan`.
  - 52 tests, 25 mutants all caught.
- **AISLE evaluation:** `graphs/pick_at_so101_pick.yaml` (`AISLE_PLANNER_WAYPOINTS=so101_pick` on `spec-so101-planner`), run `20261201-025222-012a13`.
  - **10/10**, mean t_end 29.68 s (baseline 30.21 s).
  - 306 dry runs + 306 moves, 0 refused.
  - budget-guard: 28,953 commands, 0 clamped, **0 violations**.
  - **Phase 3 done-criterion met.**
- **Findings:**
  - Straight down is out of reach on the real table 5 cm above it (wrist limit). At −60° picks plan at 42 of 49 table grid points, so Phase 4 uses the tilted approach.
  - AISLE's `approach_m` is ~5–18 cm (pregrasp at the shelf front, x = 0.24), not 15 cm.
  - At r ≈ 0.43 m a horizontal TCP tops out at z ≈ 0.265. The lift stops 5 mm short of that edge (the joints change fastest there) and the retract rises the rest while it backs out. AISLE's own planner just accepts the error (2 cm IK tolerance).
  - Roll and position must be solved in turns on the table: one round left the roll 1.85° off.
  - AISLE: a new manifest in `registry/` changes the frozen `bnd-task-band-calibration-v18` hash, so the variant is an env option on the registered node, not a new node. Two `test_matched_*` monolithic tests time out (58 s subprocess) on this machine, on clean main too.
- **Next:**
  - draft PR to moxin-org/AISLE (`gary/pick-at-planner`, `d044bc1`) after review;
  - Phase 4: wire `pick.py` into the so-arm101 skill tools (top approach, dry run before go).

### 5.56 Review fixes for skills #16 and #17 (2026-12-01)

- **#16** (`6500995`), table-point camera fit:
  - **Same camera position:** the sweep saves its camera-check frame (`<log>.reference.png`, sha256 in the log). The table-points file names its `frame`. `fit-camera` compares the two (ORB + RANSAC homography, max corner shift ≤ 1 px).
    - Real C920 frames: 0.10–0.20 px at one position, 148–975 px after the camera moved.
    - Old sweeps have no reference frame: re-sweep before the next table-point fit.
  - **Physical marks, not rows:** same label or tips within 10 mm = one mark. Each counts once (≥ 6), weighs one, is held out with all its rows, and gives one held-out miss.
  - **Coverage:** new check `table_mark_coverage` ≥ 0.5 of the sweep's tip area. The real accepted fit is unchanged (2.82 mm) and covers 3.25.
  - **Joint offsets:** `--fit-joint-offsets` only writes `<out>.joint-offsets.json` (diagnostic, exit 1), and loaders refuse it.
  - 19 mutants caught.
- **#17** (`d4f622e`), `get_object_position` from the camera:
  - saved frames answer `REPLAY of <image> (captured <UTC>; not a live camera reading ...)`, and only `camera_verified` readings answer `x=..., y=...`;
  - the config is type-checked, with a structured `ERROR:` and a JSON answer even on unexpected exceptions;
  - coordinates only from exit 0 plus exactly one valid object;
  - 18 mutants caught.
- **#19** is stacked on #17: rebase it once #17 is approved.
- **Running bridge:** it still runs `local/demo-integration`, which has neither fix. The PRs are being worked in worktrees `octos-skills-pr16` and `octos-skills-pr17`.

### 5.57 Review fixes for skills #18 and #19 (2026-12-01)

- **#18** (`97b304f`), bridge MCP skill tools:
  - a cancelled call now stops the skill like a timeout (SIGINT, SIGKILL after 5 s, shielded) before the cancellation goes on;
  - the skill dir is made absolute before running `main` (relative `OCTOS_SKILL_DIR` works);
  - the manifest is validated whole (`"tools": null` serves no tools instead of aborting startup);
  - success needs exit 0 plus a JSON boolean;
  - 17 mutants caught.
- **#19** (`a382af7`, rebased on #17 `d4f622e`, force-pushed with lease):
  - **Dry-run binding:** the record binds the robot (bridge URL, arm, rest, ranges, margin, floor), the motion (target, height, dwell, z_table, table file sha256) and the route, which is re-planned and compared before moving.
  - **One go per dry run:** the record is claimed by atomic rename, so exactly one go wins.
  - **Interpreter:** compared as given (not resolved), with a re-exec guard.
  - **Shared scripts:** `SO101_LOCALIZATION_DIR` / `SO101_CALIBRATION_DIR` explicit; a copied skill gives an ERROR naming the variable.
  - #17's fixes moved into the shared `object_position.py`.
  - 17 mutants caught.
- **Worktrees:** `octos-skills-pr16` … `pr19`. The running bridge still uses `local/demo-integration` (none of these fixes): rebuild that branch from the PR heads before the next real-arm demo.

### 5.58 Second review round for skills #16 / #17 / #19 (2026-12-01)

- **#17** (`8dab44e`): with `device`, no `camera_verified: true` → `ERROR`, no coordinates; a replay needs an explicit `image` and names it. My earlier test had locked in the wrong behaviour (an unverified device answered as a replay); replaced.
- **#19** (`be68039`): rebased on it; the same rule is in the shared `object_position.py`.
- **#16** (`d12f0ed`):
  - `frame_sha256` is recorded when the pixels are read and checked before fitting, so a replaced photo is refused;
  - coverage = shared hull area / sweep hull area (0..1), and the real marks give 1.0 (the old ratio said 3.25, a symptom I missed);
  - rows are grouped by pixel too (10 px), and rows of one mark that disagree are refused.
  - **Next real fit:** it needs a new sweep and a photo whose hash is recorded at annotation time.

### 5.59 Third review round on skills #16 / #18 / #19 (2026-12-01)

- **#16** (`4ef5f3b`):
  - **Coverage:** computed in float64 (monotone-chain hulls, a Sutherland–Hodgman clip), not OpenCV's float32 `intersectConvexConvex`. A fuzz found OpenCV reporting 1.0 where the true overlap is 0.383; that case is now a regression test. The verdict is judged unrounded.
  - **Copied rows:** exact copies are dropped before weighting.
  - **One read:** the annotation file is read once, and each photo is read once (hash and decode from the same bytes).
- **#18** (`286190f`):
  - **Cancellation:** MCP cancellation arrives through anyio, whose level-triggered cancel re-raises at every await. My fallback `await stop` was unshielded and cancelled the stop itself. The stop is now a detached, strongly held task waited on only via `shield`, with a regression test over a real MCP client session and `notifications/cancelled`.
  - **Bad skill configs:** a list tier, a huge timeout, a misspelled SKILL.md tier or list frontmatter now skip the skill; the robot verbs stay.
- **#19** (`d9a7946`):
  - **Before power:** `plan_point_at` checks every leg plus the return to rest, and the node plans the first leg and the return before power.
  - **Plan binding:** the dry-run record binds the exact plan (joint goals, gripper, speeds, return, start within 1°), and the go executes that same plan.
- **Lesson:** a test that cancels a task once (`task.cancel()`) does not exercise anyio's level-triggered cancellation. Test through the real protocol.

### 5.60 Fourth round on skills #16 / #18 / #19 fixed (2026-12-01)

- **#16** (`e36c944`): copied rows are compared as numbers (0, 0.0 and -0.0 are equal), not as JSON text.
- **#18** (`ddace0e`):
  - **Shutdown:** the lifespan drains the skill stops after the MCP sessions end, and a stop cancelled by the loop kills the skill at once.
  - **Paths:** the skill dir is resolved once (`Path.resolve()`) before SKILL.md is read.
- **#19** (`49232f5`):
  - **Start:** the node's first-leg plan (before power) reports its start, which must match the plan's start within 1°.
  - **Return:** it is an explicit leg (target and speed in the authorization), checked from where it starts, and planned by the node before it moves.
  - **Limits:** the node's whole `limits` are bound into the robot identity.
- **Pattern across these rounds:** each fix closed the reported case, but the reviewer found the next layer each time (cancellation → shutdown; rounded route → start and return; JSON dedupe → numeric). Ask "what else feeds this decision?" before calling a binding complete.

### 5.61 Fifth round on skills #18 / #19 fixed (2026-12-01)

- **#18** (`dae4587`):
  - **Process group:** `main` runs in its own process group; the stop sends SIGINT to the whole group, then SIGKILL to what is left after the grace.
  - **Pipes:** after the stop they are drained, so no fd leaks per cancel.
  - **Symlink loop:** an unresolvable skill dir degrades to verbs only.
- **#19** (`1332b13`):
  - **Power:** the `enable_torque` reply's held pose must equal the plan's start (1°) before the first leg; otherwise stop and hold.
  - **Torque off:** after the bound return leg, `torque_off_at_rest()` checks rest and turns the torque off, with no extra `move_to_named`.

### 5.62 Sixth round on skills #18 / #19 fixed (2026-12-01)

- **#18** (`3425bab`):
  - **Stop never hangs:** it reads and drops the skill's output, and every wait after SIGKILL is bounded. A stderr flood had paused the reader, so `Process.wait()` (which waits for the pipes) hung.
  - **One SIGINT per stage:** to the group if main leads it, else to main.
- **#19** (`3e99778`):
  - **Per-arm lock:** an exclusive `flock` per bridge and arm in `SO101_LOCK_DIR` (not TMPDIR) for the whole dry run or go.
  - **Table read once:** checked and hashed from the same bytes.
- **CI:** no workflow has ever run on a fork PR in octos-robot-skills (not even `action_required`). A maintainer must enable or approve fork-PR workflows; until then, quote the local CI mirror.
- **Process:** this round I reproduced the hang with a failing test **before** fixing it (the test timed out on the old code).

### 5.63 Moving forward on #18 / #19 (2026-12-01)

- **#18** (`f619d16`):
  - a cancel during the subprocess start now still stops it (the spawn is shielded; a detached stop waits for the start);
  - pipes are closed on every stop path.
  - **Lesson:** a test that ends the event loop hid the bug, because GC killed main. Check with the loop still running, as in the bridge.
- **#19 design decision:** stop patching the client-side lock. A per-arm flock can never order callers that bypass it (another URL alias, another lock dir, direct vendor verbs).
  - **Node lease:** the bridge design puts the controller slot in the vendor node (`cmd_token`, `robot.release_control`), and `so_arm101_node` lacked it.
  - **Proposal posted on #19:** add a motion lease in `so_arm101_node` (a new node PR), and split #19 into `get_object_position` (merge now) plus a `point_at` follow-up that holds the node lease.
  - **Open review items:** confirm the split, verb names, gated verbs, TTL, and stop/estop exemptions.

### 5.64 #18 ready; #19 split to observe only (2026-12-01)

- **#18** (`78b7519`): test-only fix. `_alive()` treats a missing `/proc/<pid>/stat` as exited. Ready to merge.
- **#19** (`d275fff`, force-pushed with lease, still stacked on #17): observe only. It keeps `get_object_position`, the shared `object_position.py`, the interpreter override and `SO101_LOCALIZATION_DIR`; the title and description are updated.
- **point_at:** the earlier work is preserved on `gary/so-arm101-point-at` (`3e99778`).
- **Next, the node lease PR** (`so-arm101-dora-node`, from `upstream/main`):
  - verbs `robot.acquire_control` / `robot.release_control`, with a per-motion-sequence ownership token that reaches the node (not the bridge's shared `auth.cmd_token`);
  - gate torque, moves and the gripper to the owner; read-only plans report blockers; stop, estop and reads always open;
  - propose the TTL and renewal; test overlapping clients and expiry during motion.
- **After that:** rebase point_at onto the lease as a follow-up PR.

### 5.65 Node motion lease PR; point_at holds it (2026-12-01)

- **Node PR [#15](https://github.com/dorarobotics/so-arm101-dora-node/pull/15)** (`gary/motion-lease`, `3f97f67`, from upstream/main):
  - `robot.acquire_control` (safe_motion) answers a random 128-bit `lease_id`; `robot.release_control` (emergency_override) needs the owner's own id.
  - **The token travels in `params.lease_id`.** The bridge forwards params unchanged (HTTP and MCP schemas are `additionalProperties: true`), so no bridge change is needed; the shared `auth.cmd_token` stays as it is.
  - **Gated to the owner while held:** enable/disable torque, both moves, the gripper verbs. Others get `CONTROLLER_BUSY` with the holder label and time left. Always open: stop, estop, clear_estop, state reads, heartbeat, the advert. No lease held = old behaviour.
  - **Proposed TTL:** default 30 s, at most 300 s; every accepted owner command (or acquire with `lease_id`) renews it; plans and heartbeats do not. A move that could outlast the lease → `LEASE_TOO_SHORT` up front. A lapse emits `lease_expired`; a move in flight ends `LEASE_EXPIRED` and holds. A stale token → `LEASE_EXPIRED`, never ignored. Estop/watchdog revoke every lease; acquire is refused while estopped or while the arm is moving.
  - The token never appears in state, `get_joint_state`, the advert or another caller's error. Plans report the lease codes as blockers. Leases are per arm; the base is not gated.
  - 56 tests; 25 mutations all caught; CI mirror green on 3.10–3.12 (180 passed).
- **point_at** (`gary/so-arm101-point-at`, `8df40fd`, pushed; no PR yet, it waits for node #15 and #19):
  - the flock is gone; a go leases the arm (holder `point_at`, ttl 30 s) before re-making its plan and releases it however it ends; every plan/torque/move carries the token; a node without leases refuses the go; a dry run takes no lease.
  - `Session.leased()` / `Session.call()` in `so101_route.py`; FakeBridge emulates the node's lease.
  - 15 mutations all caught; CI mirror green on 3.10–3.12 (451 passed).
  - **End to end against the real controller** (simulated servos, in process): B's acquire and B's unleased move are refused (`CONTROLLER_BUSY`), B's plan shows the blocker, B's stop works, and B leases after A releases.
- **Next:** review of node #15; then rebase `point_at` onto #19 (observe only) and open its PR; rebuild the integration branch before the next real-arm run.

### 5.66 Node #15 review fixes (2026-12-01)

Review held #15 at `3f97f67` (bridge-level lease isolation verified). Fixed in `9e1e9c9`, each reproduced by a failing test first:

- **P1 watchdog masked by lease expiry:** `tick()` decides the watchdog before expiring leases; `handle()` also checks it against the pre-request beat (same race via a request before the tick). Tested with `ESTOP_ACTION=torque_off`: estop latches, torque off.
- **P1 malformed params escaped `handle()`:** non-string `arm` (pre-existing on every verb), ints too large for a float (`ttl_s`, joints, speed, percent, base; pre-existing outside the lease), non-ASCII or oversized `lease_id` → `INVALID_PARAMS`. Backstop: any other handler exception → `INTERNAL_ERROR`, node keeps running.
- **P1 lapse claimed a hold that failed:** answer has `data.hold_confirmed`; the message says not confirmed.
- **P2 release mid-move let others in:** the token is void at once, but the arm stays reserved (`releasing: true`, answer `pending`) until its move ends and any hold is confirmed; same for lapses (reported once).
- Open question: should `enable_torque` be refused while an arm is moving, in general (pre-existing, unrelated to leases)?
- 19 new mutations all caught; CI mirror green on 3.10–3.12 (204 passed). Reply posted on #15.

### 5.67 Node #15 third round (2026-12-02)

Three more edge cases reproduced in the simulator at `9e1e9c9`, addressed in `e22d32a` and `b06c3b6`:

- **P1 clear_estop on the latching request:** a `clear_estop` that is the very request on which the watchdog latches is refused (`ESTOPPED`); a later request clears it.
- **P1 NaN speed bypassed `LEASE_TOO_SHORT`:** non-finite `speed_deg_s` → `INVALID_PARAMS` in `_joint_target`; `Trajectory.plan` also refuses non-positive or non-finite speeds (`nan <= 0` is false).
- **P2 lapse event hid a pending hold:** `moving` / `ok` / `failed.hold` reflect a hold still unconfirmed from a stop, plus `hold_confirmed` on the event.
- **Lesson:** before pushing a review fix, `git fetch` the branch: a maintainer may have pushed to it.
- CI mirror green on 3.10–3.12 (213 passed); with the bridge installed, 215 passed. Reply posted on #15.

### 5.68 Node #15 merged; point_at PR #20 (2026-12-02)

- **Node #15 merged** as `8733dfa` (squash of `e22d32a`; request path already refuses NaN). Local node `main` fast-forwarded.
- **Skills #16–#19 all merged.**
- **point_at PR [#20](https://github.com/dorarobotics/octos-robot-skills/pull/20)** (`gary/so-arm101-point-at-lease`, `25572cf`, from upstream/main): the point_at work ported onto #19's observe-only skill (point_at.py and so101_route.py taken whole; the calibration-motion test merged three-way; only observe-only wording dropped). A go holds the node lease for its whole duration; no client lock. SKILL.md gains a lease section for raw-verb callers and the lease codes.
  - 15 client mutations all caught; CI mirror green on 3.10–3.12 (bridge 156, skills 512 passed); in-process e2e against the merged node passes.
- **Next:** review of #20; node PRs #13 (IK) and #14 (pick planner) still open; rebuild `local/demo-integration` (main + #20) and restart the bridge before the next supervised real-arm session (Phase 4 prerequisite).

### 5.69 Bridge restarted on the lease code (2026-12-02)

- `local/demo-integration` rebuilt as upstream/main + #20 (`cf26e16`; tree identical to #20's head). The old state is kept as `local/demo-integration-before-lease` (`84dde0d`). It held only the old PR commits, no local-only changes.
- The node is the editable so-arm101-dora-node checkout, now on `main` `8733dfa` (lease; no IK/pick yet: #13/#14 open).
- Arm checked before the stop: at rest (within 0.3 deg of `rest_pose_newarm_v6`), torque off, not moving, not estopped. Old bridge stopped; restarted with the same env and `dora run calib_data/demo/so-arm101-bridge-mcp.yaml`, log `calib_data/stage5/bridge_so_arm101_lease.log`.
- **Live check, no power, no motion:** the advert lists `robot.acquire_control` / `robot.release_control` and `control`; with a lease held, another caller's plan shows `CONTROLLER_BUSY` and its `enable_torque` is refused (`CONTROLLER_BUSY`); the owner's plan shows only `NOT_ENABLED`; release answers `released: [arm]`; torque stayed off throughout. The MCP facade now exposes the two lease verbs.


### 5.70 Node #13 / #14 review fixes (2026-12-02)

Review held both (#14 depends on #13: merge #13 first, then rebase #14). #13 rebased onto main (`d3ffc4b`), #14 onto it (`564cb9a`); both force-pushed with lease; replies posted.

- **#13 IK:**
  - fixed wrist_roll outside bounds → `IKError` (was silently clamped);
  - bounded steps hold a joint on its bound (active set) instead of clamping after the step: 37 → 35/200 single-seed failures; the rest are other-branch targets; `restarts=True` (off by default, may land far from the seed) solves all 200;
  - approach scaled by its largest component before normalising (1e200 overflow);
  - README: IK in its own section; the one-seed/one-branch limit documented.
- **#14 pick:**
  - `clear` was one waypoint back to the transfer pose: it went down when the place was above `transfer_z` (all 60 such cases), and could swing 48.5° / 11.8 mm off the vertical (place (0.14, 0.15, 0.015), transfer_z 0.12). Now a chained-IK line straight up; a place less than `min_lift_m` below `transfer_z` is a `PlanError`;
  - every line step is also halved where the node's joint-space move strays more than `max_deviation_m` (2 mm);
  - `thin()` keeps waypoints needed to stay under `max_step_deg`.
- Mutations all caught; CI mirror green (#13: 260, #14: 327 passed; 329 with the bridge).
- **Pending:** re-run the AISLE pick-at planner graph on the new #14 before its AISLE PR (clear and refinement change the waypoints). The node checkout is back on `main` (the running bridge's code).


### 5.71 Node #13 / #14 second round (2026-12-02)

- **#13** (`8810670`): `tol_m` must be a positive finite number (`inf` returned the seed, 1.86 m off); bool refused too.
- **#14** (`5252ca2`, rebased onto it):
  - `thin()` also checks each merged move (the node's joint-space line) stays within `max_deviation_m` of the path it replaces; greedy farthest-valid choice; neighbours always valid. Reproduced: a thinned table clear 4.18 mm off the vertical (1.11 mm unthinned) → 1.11 mm.
  - `_check_profile()` shared by `plan_pick` / `plan_place`: NaN / negative `min_lift_m` (and every number a check relies on) refused.
- **Lesson:** a mutation made the greedy loop spin forever and the mutation run hung ~80 min unnoticed. Bound such loops in the code (the neighbour fallback now ends the search by construction) and give every mutation run a per-test timeout. Also again: `pkill -f` with a pattern that appears in your own command line kills your own shell.
- Mutations all caught (2 survivors were redundant code, removed); CI mirror green (#13: 266, #14: 357; 359 with the bridge). Replies posted.


### 5.72 Node #13 / #14 third round (2026-12-02)

- **#13** (`aef16c6`): `tol_m=10**309` → `IKError` (float conversion inside a try), not `OverflowError`.
- **#14** (`9fda06a`): review replayed a `thin()` merge at 2.48 mm that seven samples saw as 1.84 mm. Fix: `_within()` proves the bound instead of sampling: `REACH_M` (m/rad per joint, from the URDF; first translation counts only off-axis) bounds the TCP speed, so between checked points the deviation is at most (d0 + d1 + speed·h)/2; halve until it holds; refuse on a point over the limit or after 2000 evaluations. Used by thin() and the line refinement. thin() also refuses NaN / negative / non-numeric limits. Regressions now replay at 100 points and assert 2.0 mm.
- **Lessons:**
  - A mutation run is only valid if the unmutated code passes: a failing new test made every mutant look "killed". The script now checks a baseline first.
  - A test meant to show a bound matters must be built so only that bound decides (the spike parameters were searched numerically: true bound refuses 3 mm, half the bound misses it, 1.5 mm is proved within the cap).
- Mutations all caught; CI mirror green (#13: 267; #14: 373; 375 with the bridge). Replies posted. Node checkout back on `main`.


### 5.73 Node #13 / #14 merged; AISLE draft PR #664 (2026-12-02)

- **Merged** (review passed; squash, pinned with `--match-head-commit`, GitHub CI green on 3.10–3.12): #13 → `ad315ed`, then #14 rebased onto main without #13's commits (tree identical to the reviewed `9fda06a`) → `120e642`. Local node `main` fast-forwarded.
- **AISLE rerun** with the merged vendor planner: run `20261202-212751-fb153d`, **10/10**, mean t_end 29.77 s, 10 enables + 315 dry runs + 315 moves, 0 refused/blocked, budget guard 29,008 joint commands 0 clamped 0 violations (counted as for the earlier 28,953), planning ~0.25 s per grasp; 9 PREEMPTED = final move home preempted by the reset.
- **AISLE branch** rebased onto upstream `2b3864a` (`208e227`); the three generated files regenerated with `tools/docs_inventory.py` / `tools/benchmark_release.py` (`--check` pass; only the graphs hash moves).
- **Unit suite** (serial, 1 h 46 min; pytest-xdist is not installed): 5,305 passed, 57 skipped, 16 failed, all matched-run subprocess tests that also fail on clean main. Three of them passed once on main, then failed on a second run there: the run controller's 20 s pre-spawn deadline is mostly spent hashing ~130k runtime files (`capture_runtime`), so they depend on the disk cache. Check main by switching the main checkout (detached), not a worktree: the editable install imports the main checkout's source.
- **Draft PR [moxin-org/AISLE#664](https://github.com/moxin-org/AISLE/pull/664)** opened.


### 5.74 AISLE #664 and skills #20 review fixes (2026-12-02)

- **AISLE #664** (`c2d9cc8`):
  - P1: `PickAtPlanner` aborts on any move (or enable) that is not `ok`, whatever the code; it used to close the gripper after a NOT_REACHED / PREEMPTED final advance (the close's dry run cannot tell). The base `staged_plan` planner (continues past NOT_REACHED) is unchanged.
  - P2: the test file lacked `pytestmark = pytest.mark.unit`, so `-m unit` deselected all of it (AISLE marks unit tests per file). Added; it now fails instead of skipping when `AISLE_SO101_NODE_SRC` is set but does not import. `ci/unit-linux` clones so-arm101-dora-node at 120e642 into `$RUNNER_TEMP` and sets `AISLE_SO101_NODE_SRC`. (Note: `test_spec_so101.py` upstream has no unit marker either.)
- **Skills #20** (`459ac5a`):
  - P1: the CLI `point_at.py --go` had its own path with no lease and no dry run. Now `point_at.run_tool()` holds binding + lease + execution, and both the skill main and the CLI call it; `execute()` refuses without the lease.
  - P1: the dry run binds the node's advertised `robot_id`; a node advertising none is refused.
  - 7 new tests fail on 25572cf; 7 mutations all caught; CI mirror green (519 skills, 156 bridge).
- Replies posted on #20; #664 reply after its CI.


### 5.75 #664 rebased; #20 hold timing and library go (2026-12-02)

- **AISLE #664:** abort behaviour and pinned-vendor CI confirmed. CI on c2d9cc8: `ci/unit-linux` 5,355 passed / 57 skipped / 0 failed with the vendor clone (same skip count as local, so the planner tests ran); rust jobs pass; macOS `ci/unit` still running. Rebased onto main 964b70d (`813b135`, clean; generated files still current). Still a draft.
- **Skills #20** (`42d87c7`):
  - P1: the hold was a fixed count of read+sleep rounds (0.5 s reads: a 10 s hold took 35.5 s, the lease lapsed, the return was refused with torque on). Now a monotonic deadline (sleeps capped at it); `Session.renew_lease()` (acquire with lease_id) before the hold, every 10 s in it, and before the return; hold reads time out after 10 s (`Bridge.call_with_timeout`, `Session.read_timeout_s`). Real node accepts the renewal (in-process check).
  - P2: library `point_at()` has no `go`; the motion is `_execute()`, called only by `run_tool`.
  - Tests use a fake monotonic clock; `FakeBridge` can lapse the lease like the node (clock + ttl, renewed by accepted motion commands and renewals only). Mutations all caught (two survivors got targeted tests: the sleep cap and the renewal-reply check). CI mirror green (skills 524, bridge 156).


### 5.76 #20: every read keeps the lease and its deadline (2026-12-02)

- Review on `42d87c7`: slower reads still broke timing. P1: 8 s reads, hold confirmed by the 4th (~33 s) — the first renewal came after `verified_hold()`, so the lease lapsed. P2: 9 s reads made a 10 s hold take 18.2 s (read after the deadline check, fixed 10 s timeout).
- Fix (`0a6de00`), in `Session` for every state read of a go: renew before a read once 10 s have passed since the last renewal (counted from send time; acquire, accepted motion command, or renewal), reads and renewals capped at 10 s (so never 20 s unrenewed vs a 30 s ttl); `Session.read_deadline`: no read starts after it, each read limited to the time left (`ReadDeadline`). Confirming the hold has `HOLD_CONFIRM_S` 10 s (stop on expiry). In the hold, a deadline-cut read ends the hold there (after one check; the first check always runs).
- **Design note:** aborting on a deadline-cut read in the hold would fail almost every go with slow-but-working reads; ending the hold there respects the deadline without that.
- 14 mutations all caught (the survivors of the first pass got Session-level unit tests); CI mirror green (skills 533). Reply posted.


### 5.77 #20: one deadline per request; only a real timeout ends the hold (2026-12-02)

- Review on `0a6de00`: P1 a connection reset 0.2 s into the hold became ReadDeadline (any failed read whose timeout was the time left), so the go returned and reported success; P2 a 6 s renewal made a 10 s hold take 15.1 s, and urllib's per-read timeout let a trickled chunked body through at 0.53 s with a 0.25 s timeout.
- Fix (`0c92c2a`): `Bridge.call_with_timeout` uses http.client plus a timer that shuts the socket at an absolute deadline for the whole request; `BridgeTimeout` (timeouts and answers completed late) vs plain `RouteAbort` (refused/dropped). `Session._bounded_call` serves reads and due renewals alike (cap and time left); only a `BridgeTimeout` that ends at the deadline is a `ReadDeadline`.
- New `tests/test_so101_route_http.py` against a real local HTTP server. All mutations caught (three survivors got targeted tests: a late-complete answer, a cap timeout before the deadline, a drop exactly at the deadline). CI mirror green (skills 543).
- **Hardware:** the arm's USB serial (`/dev/serial/by-id/usb-1a86_...`) disappeared at 20:02:52; the bridge reports `HARDWARE_ERROR servo 1: transport error (EIO)` and keeps running. The arm was at rest with torque off (never powered this session). Needs a person to check the cable / power before any real-arm work.
- **Serial link restored** at 20:14 (re-enumerated on `ttyACM1`). The node kept the dead port open, so the bridge was restarted with the same env (log `stage5/bridge_so_arm101_relink.log`): healthy, arm at rest (within 0.3 deg), torque off, not estopped, no lease. The bridge still serves `local/demo-integration` = main + #20 at 25572cf (not the later #20 fixes).


### 5.78 Status: #20 merged, #664 approved (2026-12-03)

- **Skills #20 merged** as `518a971` at head `288cd8f` (including `222b97f` and `288cd8f`, which bound DNS lookup/connect by the request deadline and handle `Connection: close` responses, with tests). CI mirror on merged main (3.12): skills 549 passed, bridge 156.
- **AISLE #664:** approved, all four CI jobs green (`ci/unit` macOS 1 h 21 min), mergeable, not behind main.


### 5.79 Phase 4 started: pick_at / place_at (PR #21), sim, real dry run (2026-12-03)

- **Bridge on main** `518a971` (old demo-integration kept as `local/demo-integration-before-main-518a971`).
- **Design decisions:** two tools (`pick_at` then `place_at`, arm held powered between them), the same dark 3 cm object, place spot given per call.
- **Skills PR [#21](https://github.com/dorarobotics/octos-robot-skills/pull/21)** (`gary/so-arm101-pick-place`, `d885e42`): `pick_place.py` on the node's `so_arm101_node.pick` (via `SO101_NODE_SRC`); −60° approach, grasp at mid-height, gripper 100 % open then closed toward 0 % until `gripper_blocked` (no object width needed; the node caps the gripper at 50 % torque); a holding record binds `place_at` to the pose, robot and time `pick_at` left; point_at's guards (dry-run binding per tool, `robot_id`, lease, every leg node-planned, route checked vs margins and floor before power, deadlines). 33 tests; 21 mutations, all caught but one equivalent; CI mirror green (582 + 156); CI clones the node at 120e642.
- **Sim:** a second bridge (`SO101_BACKEND=sim`, port 8774, own TMPDIR) and one MCP session: real camera → (0.214, −0.093); `pick_at` dry run → go stopped at `close_1: the gripper closed on nothing` (sim has no object: the guard working); `place_at` refused (nothing held). The full success path ran in process against the real controller with the sim gripper blocked at the close: pick holds, place puts down, rest, torque off, lease released.
- **Real bridge** restarted on `local/demo-integration` = main + #21 (`19fabd5`) with `SO101_NODE_SRC`; log `stage5/bridge_so_arm101_pickplace.log`. **Real dry run** of `pick_at` at (0.214, −0.093): pregrasp 58 mm up, down the −60° line to 15 mm, close, lift to 55, back out to 98 mm. Nothing moved.
- **Next:** supervised fresh dry run (the record lasts 10 min) and the first real pick go; `place_at` dry run then go. Five attempts, ≥ 4 successes, video, per-attempt localization error.


### 5.80 Real attempt 1: closed above the object; arrival correction (2026-12-03)

- **Attempt 1** (supervised): object located at (0.214, −0.093); fresh dry run; `pick_at` go stopped at `close_1: the gripper closed on nothing` and held (the guard working). The arm reported the tip at (0.2185, −0.0981, **0.023**) vs planned (0.214, −0.093, 0.015): 8 mm high, about 7 mm sideways; gripper 1.7 % (fully closed). **Visual check confirmed the jaws closed above the object.** Recovery: `plan_named rest` (4.1 s, lowest TCP 12.8 mm at rest) → `move_to_named rest` → `disable_torque`.
- **Cause:** the node settles each joint within 2 deg; under gravity in that stretched pose the shoulder and elbow settled short, which the encoders show.
- **Fix** (`49fbd0f` on #21): after the last advance (and the last lower) the tip measured from the node's reported joints must be within 3 mm; otherwise move the goal on by the error left (node-planned), at most 4 deg per joint and twice; the close / release keep the corrected goal (else the arm sags back). A correction the node refuses (e.g. below its floor) also stops. 39 tests; all mutations caught; CI mirror green (589).
- After attempt 1 the object was found at (0.229, −0.096). New dry run there: pregrasp 58 mm, down the −60° line to 15 mm, close, lift 55, back out 98 mm.
- **Counting:** attempt 1 was before the fix; the 5-attempt series (≥ 4 successes) starts after it.


### 5.81 Series attempt 1: the correction fought the node; grasp low + check (2026-12-03)

- **Series attempt 1** (after 49fbd0f): object at (0.229, −0.096); fresh dry run; go stopped at `advance_2_corrected: NOT_REACHED {'shoulder_lift': -2.1}`, holding, gripper open; tip (0.2345, −0.0979, 0.0205). Recovery (approved): rest plan (4.6 s, lowest TCP 12.8 mm at rest), `move_to_named rest`, `disable_torque`.
- **Lesson:** commanding past the goal to cancel a steady gravity error is a goal the node's 2 deg settle check calls NOT_REACHED (and its hold-in-place then sags further). Compensation belongs in the node, or not at all; the client must work inside the node's tolerance.
- **Fix (`531b3ad` on #21):** grasp low (8 mm above the table, ≥ floor + 3 mm, never above mid-height); no correction moves; before the close, check from the node's joints that the tip is around the object (≤ 8 mm across the jaws, ≤ 15 mm along the approach, below 70 % of the object), else stop without closing. Place has no correction (≈ 1 cm along the approach). 41 tests, all mutations caught, CI mirror green (591).
- New dry run: object at (0.212, −0.070): pregrasp 51 mm, down to 8 mm, close, lift to 28 / 48 mm, back out to 91 mm.
- **Series count so far:** attempt 1 failed (stopped safely, before any close). Attempts before the fixes are not counted in the series.


### 5.82 Series attempt 2: the jaws opened one above the other and pushed the cube (2026-12-03)

- **Series attempt 2** (supervised, after `531b3ad`): object at (0.212, −0.070); the go reached the grasp and closed on nothing; the arm held at the grasp pose (torque on, tip about 5.5 mm, gripper 1.7 %, no lease). **Observed a jaw coming down on top of the cube and pushing it away.**
- **Cause:** the grasp gave no jaw direction, so the wrist kept its rest roll (−2.6 deg) and the jaws opened in the approach's vertical plane (TCP x axis only about 0.09 across the approach). The lower jaw met the top of the cube before the tip got low.
- **Fix (`63bb3b6` on #21):** the grasp sets the jaw direction (TCP x axis) level and square to the approach; the node's planner turns the wrist roll to match. Both signs are planned and the one with the smaller wrist-roll turn is used; if the node refuses one, the other still goes. The test fake now models jaw orientation (jaws not across push the object 1 cm on). 46 tests; all 5 mutations caught (jaw set, jaw level across, shorter turn, both sides tried, check runs); strict lint clean; CI mirror green on 3.10–3.12 (596). Merged into `local/demo-integration` (`b165ae9`); the bridge reads the skill per call.
- **Recovery plan:** `plan_named rest` 4.0 s, lowest TCP 5.5 mm at the start, no blockers; then `move_to_named rest` and `disable_torque`.
- **Series count so far:** attempt 1 failed (stopped before the close), attempt 2 failed (closed on nothing; the cube was pushed). Three attempts left in this series of five, so ≥ 4 successes is no longer possible here; the count restarts with a new series of five after this fix.


### 5.83 Fixed jaw, jaw axis, gentle close; a pick that gripped (2026-12-03/04)

- **Roll short and go binding** (`c928786`, `75a7450` on #21): an 80 deg wrist turn settled 3.6 deg short (NOT_REACHED); and a go was refused because the IK starts from the joints read and a one-tick reading change moved every goal. A go now solves from its dry run's start (still refused past the 1 deg start tolerance). The roll-short acceptance was later dropped (below).
- **Series attempt (new set) 1:** after `75a7450`, tip reached 6 mm short along, 0 across, z 3 mm (below the node's 5 mm floor: the floor checks only planned goals; follow up). Closed on nothing; the cube was pushed about 2 cm. Observed the tip about 13 mm right (-y) of the cube.
- **point_at hover** at the relocated cube: the tip held within 2 mm of the target directly over the cube, confirming **localization is good** and the miss was gripper geometry.
- **Fixed jaw** (`33e0c99`): only one jaw moves and the TCP is at the fixed jaw, so placing TCP over the centre puts the fixed jaw on top of the cube. The TCP now offsets by half the width + 5 mm (20 mm) beside the centre, away from the opening; check across tolerance 4 mm; place shifts back by half the width.
- **Jaw axis** (`c6561a2`): at the pregrasp (roll −75.8°), the moving jaw opens along TCP **−y**, not `x` as `pick.py`/`Grasp.jaw` docs previously stated; a roll-only turn to +12.6° placed the jaws side by side with the moving jaw to the right (−y confirmed). The grasp now aligns −y with the opening; wrist turns stay within −9°..+5° over the workspace. The roll-short workaround was removed. **Follow-up:** node doc fix PR.
- **Attempt (new set) 1 again, after the axis fix:** grasp aligned cleanly (fixed jaw on the cube's left, moving jaw closed from the right). Then `close_1: HARDWARE_ERROR servo 6 reported overload`; the hold, reads, estop's hold and `disable_torque(force)` all failed on the overload flag. Recovery: held the arm, cycled servo power, then `disable_torque(force)`.
- **Cause:** close goal 0 % with the cube at 18.9 % (measured by pinching the cube by hand, torque off) left the servo pushing at the gripper cap (500/1000, protection current 250, overload torque 25) for the 1.5 s settle. **Fix (`d14c79d`):** close goal 14 %; a reading <= 17 % holds nothing. 57 tests; mutations caught; CI mirror green (607).
- **Node follow-up:** an overload status bit on the gripper causes every read and write of the whole arm to raise `HARDWARE_ERROR`, preventing the arm from being made limp; the gripper's own protection should not lock out the arm.
- **Series count (new set):** attempt 1 failed (gripped correctly, gripper overload, no lift/place).


### 5.84 Phase 4 done: official series 5/5 (2026-12-04)

- **Code:** skills #21 at `57e9227` (fixed jaw beside the object, jaw opening along TCP -y, close goal 14 %, empty below 15.5 %), merged into the bridge's `local/demo-integration`.
- **Counting:** the first full success on this code is official attempt 1; earlier attempts ran on older code.
- **Process:** each attempt = locate, pick dry run, supervised confirm, pick go, place dry run immediately, confirm, place go, after-place camera frame. Confirming the place promptly avoids the 10-minute expiry window.

| Attempt | Pick from (m) | Place to (m) | Outcome | Cube after place (m) | Place error (mm) |
|---|---|---|---|---|---|
| 1 | (0.238, −0.049) | (0.18, 0.08) | success | (0.174, 0.077) | 6.7, unreliable (cube on the search-area edge) |
| 2 | (0.220, −0.104) | (0.20, 0.03) | success | (0.196, 0.042) | 12.6, unreliable (cube partly behind the arm exclusion) |
| 3 | (0.230, −0.086) | (0.25, 0.04) | success | (0.246, 0.044) | 5.9 |
| 4 | (0.247, 0.043) | (0.23, −0.06) | success | (0.231, −0.059) | 1.8 |
| 5 | (0.231, −0.059) | (0.25, 0.04) | success | (0.245, 0.042) | 5.1 |

- **Phase 4 done criterion met:** 5 consecutive, 5 successes (≥ 4 needed). Gripper read 17 % holding every time; no overload, no NOT_REACHED.
- **Findings:** place targets must sit inside the camera's search area and clear of the folded-arm exclusion, or the after-place estimate is clipped. Attempts 3 and 5 missed (0.25, 0.04) the same way (−4 to −5 mm x, +2 to +4 mm y): a local bias, not scatter.
- **Open:** archive demonstration videos; #21 review; node follow-ups (overload flag locks the arm; jaw-axis docs; floor check on actual pose).


### 5.85 "Put the black cube into the red plate" on the real arm (2026-12-04)

- **Scope check:** end-to-end agent harness + Nexus / AISLE / dora executing "put the cube into the plate" from natural language without ACT/VLA on the main path. Sequence: close P0 → robustness → Phase 5 (ACT comparison in Nexus sim).
- **AISLE #664:** rebased onto `upstream/main`, generated inventory and benchmark manifests current, 232 related tests pass, marked ready for review; CI 4/4 green (unit 1 h 11 min).
- **Skills PR [#22](https://github.com/dorarobotics/octos-robot-skills/pull/22)** (`gary/so-arm101-named-objects`, `f3afa1f`, stacked on #21): `get_object_position(name=..., object_height=...)` via Claude Opus 5.5 (official SDK, structured output, server-side fallback; search-area / arm / camera checks kept; `ERROR`, never a guess); `place_at(..., surface_height=...)` up to 3 cm, carry 3 cm above the release, release opening 40 % (also on the table). 54 new tests, no API calls; 27 mutants caught except one equivalent; CI mirror green (645).
- **Environment:** isolated `skill-venv` (Python 3.10 + `anthropic` 2.17 + OpenCV 4.14). A `--system-site-packages` venv failed API calls (`TypeError: process() takes no keyword arguments` under `APIConnectionError`). Camera config gained `"vision": {"model", "key_file"}`.
- **Bridge:** restarted with `SO101_SKILL_PYTHON` pointing to the isolated Python 3.10 venv (`stage5/bridge_so_arm101_named.log`).
- **Demo (supervised, each motion confirmed):** red plate (11 cm diameter, 6 mm floor, 2 cm rim; red chosen over gray/blue to avoid dark-threshold and marker colour overlap).
  1. `get_object_position(name="the red plate", object_height=0.012)` → (0.244, 0.080). First call returned an empty spot (pixel 965, 390), refused by the search-area check; repeated calls returned (564, 449).
  2. `get_object_position(name="the black cube")` → (0.200, −0.087) (colour locator 1.4 mm away).
  3. Offline check with the fake node: pick then place into the plate plans cleanly.
  4. `pick_at` dry run → confirm → go: holding, gripper 17 %.
  5. `place_at(0.244, 0.080, surface_height=0.006)` dry run → confirm → go: placed, rest, torque off.
  6. After: cube localized by name at (0.237, 0.080) (`object_height=0.042`), 7 mm from the plate centre.
- **Found:** `opentelemetry-api 1.46.0` breaks FastAPI telemetry in fresh installs (26 bridge tests fail; pinning `<1.46` restores 156/156). Opened as a separate PR.
- **Next:** robustness round (positions over the grid, rotated cube, other sizes, the (0.25, 0.04) placement bias, a second plate position), node follow-ups, then Phase 5.


### 5.86 Bridge pin and three node fixes (2026-12-04)

- **Skills [#23](https://github.com/dorarobotics/octos-robot-skills/pull/23)** (`gary/bridge-pin-otel`): `opentelemetry-api<1.46` in `bridge/pyproject.toml`. FastAPI hard-depends on it (its built-in telemetry, unused by the bridge); 1.46.0 changed `get_logger()` and broke 26 bridge tests on any fresh install. Fresh venvs 3.10 / 3.12: 156/156.
- **Node [#16](https://github.com/dorarobotics/so-arm101-dora-node/pull/16)** (`gary/gripper-overload`): `FeetechBus.tolerate()` / `faults()`; only the gripper's overload bit answers (body joints and other faults still raise); `faults` in `get_joint_state` / `robot.state`; `servo_fault` / `servo_fault_cleared` events; sim `fault()`. 10 mutants caught; CI mirror 380 passed.
- **Node [#17](https://github.com/dorarobotics/so-arm101-dora-node/pull/17)** (`gary/jaw-axis-docs`): docs: the moving jaw opens along TCP -y; recipe `jaw = a × d`; a test pins it (one opening a few degrees from the rest roll, the other about half a turn).
- **Node [#18](https://github.com/dorarobotics/so-arm101-dora-node/pull/18)** (`gary/floor-actual`): `floor_limit()` factored out; the real TCP watched against it during a move; one `below_floor` event per move; `tcp_z_m` in every move reply (report only; stop behaviour left as an open PR question). 8 mutants caught; CI mirror 377 passed.
- The node checkout is back on `main` (the bridge's skills import the planner from it).
- **Merged (squash):** skills #23 (`5f0169d`), node #16 (`71a8e3a`), #17 (`dc90e8c`), #18 (`3914886`). Node checkout fast-forwarded to `3914886` (385 passed); integration branch merged `upstream/main` (`caf8be8`); skill tests against the merged node 171 passed. Bridge restarted on them (log `stage5/bridge_so_arm101_merged.log`); `get_joint_state` now carries `faults` (empty at rest).


- **Merged by Bob (squash):** skills #23 (`5f0169d`), node #16 (`71a8e3a`), #17 (`dc90e8c`), #18 (`3914886`). Node checkout fast-forwarded to `3914886` (385 passed); `local/demo-integration` merged upstream main (`caf8be8`); skill tests against the merged node 171 passed. Bridge restarted on them (log `stage5/bridge_so_arm101_merged.log`); `get_joint_state` now carries `faults` (empty at rest).

### 5.87 Robustness 1: eight table positions (2026-12-04/05)

- **Plan:** 8 targets inside the camera's search area with at least ~40 px margin and clear of the folded-arm box (projected through the calibration); the whole chain checked offline with the fake node first. The arm carries the cube from each target to the next (each round = one pick and one place). The user may answer "c" for confirm.
- **Results** (`intern_report_material/data/robustness_positions.csv`, chart 03):

| Round | Pick from (m) | Place at (m) | Landed (m) | Error (mm) |
|---|---|---|---|---|
| 1 | (0.224, −0.081) | (0.16, −0.10) | (0.1625, −0.1026) | 3.6 |
| 2 | (0.163, −0.103) | (0.26, −0.06) | (0.2602, −0.0579) | 2.1 |
| 3 | (0.260, −0.058) | (0.21, −0.11) | (0.2112, −0.1108) | 1.4 |
| 4 | (0.211, −0.111) | (0.26, 0.03) | (0.274, 0.062) | 35.4: on the rim of the red plate left on the table |
| 5 | (0.252, 0.060) | (0.18, 0.06) | (0.1802, 0.0634) | 3.4 |
| 6 | (0.180, 0.063) | (0.25, −0.01) | (0.2541, −0.0087) | 4.3 |
| 7 | (0.254, −0.009) | (0.20, −0.09) | (0.2030, −0.0916) | 3.4 |
| 8 | (0.203, −0.092) | (0.24, 0.06) | (0.2393, 0.0616) | 1.7 |

- **8/8 picks** (gripper 17 % every time; no overload, NOT_REACHED or below_floor); **7/8 placements** within 4.3 mm (mean 2.8, RMS 3.0 mm, about the camera's own error). Round 4 was a scene error (the plate had not been removed; the target was 52 mm from its centre, on its 2 cm rim) and shows a real gap: neither `place_at` nor the agent checks that the target is clear.
- Dry runs expired 4 times while waiting for a confirm; each was redone, and the go ran only when position and route were unchanged.
- **Next:** a clear-target check before the release (proposed to the user), rotated cube (45°), the plate at other positions, the (0.25, 0.04) bias.


### 5.88 Robustness 2: plate on the right; the (0.25, 0.04) bias (2026-12-05)

- **Plate on the right** (centre (0.229, −0.095) by name), cube at (0.238, 0.061): pick, then `place_at(0.229, −0.095, surface_height=0.006)`; the cube ended in the plate at (0.236, −0.104), 11 mm from its centre (7 mm on the left, 5.85). `data/plate_demo.csv`.
- **Bias at (0.25, 0.04)**, three more placements, each picking the cube where the last left it (`data/bias_025_004.csv`): with the two from 5.84, dy = +4.3, +2.3, +3.5, +4.8, +3.7 (mean +3.7, sd 0.9 mm); dx = −4.1, −4.6, +1.8, +0.5, +0.7 (mean −1.1, sd 3.0 mm). y is systematic, x is scatter. The camera's own check at stickers 10 and 18 (5.48) read +2 to +3 mm in y in three of four, so about 1 to 3 mm is the camera; the remaining 1 to 2 mm is likely where the held cube sits (the plan assumes its middle 15 mm from the fixed jaw). Within ±10 mm; not corrected.
- **Next:** rotated cube (45°): with the fixed jaw 20 mm from the middle, a 45° cube's half-diagonal (21.2 mm) puts the jaw on a corner; the fix is about 11 mm clearance (26 mm), which needs the jaws' full opening (asked the user). Then the clear-target check before release.


### 5.89 Robustness 3: a cube turned 45 degrees (2026-12-05)

- **Gripper fully open:** the moving jaw swings about 90 deg out (the user: the tips cannot be measured against each other), so it is out of the way on the descent whatever the fixed jaw's distance.
- **Fix (`37c5213` on #21; #22 rebased to `10f296b`):** the fixed jaw comes down the object's half-diagonal plus 5 mm (26 mm) from its middle (`FIXED_JAW_OFFSET_M`), so it clears a square object at any turn (a 3 cm cube at 45 deg reaches 21.2 mm across). 65 pick/place tests (a new one over 0 to 90 deg); 3 mutants caught; full repo tests 652 passed. Bridge branch merged (`e5533dc`).
- **Real arm:** cube turned about 45 deg at (0.198, −0.091); fixed jaw at (0.209, −0.067), 26 mm away; picked (gripper 17 %, closing squared it against the fixed jaw); placed at (0.25, −0.01), landed (0.2569, −0.0070) square to the table, 7.5 mm off (dx +6.9, dy +3.0; squaring slides the cube in the jaws). `data/rotated_cube.csv`, screenshots 56, 57.

- **More turned-cube runs** (the user turned the cube in place each time; `data/rotated_cube.csv`, screenshots 58 to 63):

| Run | Turn | Pick from (m) | Place at (m) | Landed (m) | Error (mm) |
|---|---|---|---|---|---|
| 1 | ~45° | (0.198, −0.091) | (0.25, −0.01) | (0.2569, −0.0070) | 7.5 |
| 2 | ~20° | (0.228, 0.013) | (0.18, 0.06) | (0.176, 0.061) | 4.1 |
| 3 | ~60° | (0.229, 0.003) | (0.21, −0.10) | (0.204, −0.097) | 6.7 |
| 4 | ~30° | (0.204, −0.098) | (0.25, 0.04) | (0.2519, 0.0437) | 4.2 |

- **4/4 picks** (gripper 17 % each time). The cube lands square to the jaws, which turn with the pan between pick and place (run 3 landed turned ~20° to the table). Placements mean 5.6 mm, about 3 mm worse than a square cube (2.8 mm, 5.87): squaring slides the cube in the jaws. Near the folded arm (runs 2, 3) the colour blob was clipped by the arm box or hidden by the wrist; the name lookup was used.


### 5.90 place_at checks that the target is clear (2026-12-05)

- **Skills [#24](https://github.com/dorarobotics/octos-robot-skills/pull/24)** (`gary/so-arm101-place-clear`, stacked on #22): before the dry run and again before the go, `place_at` shows the vision model the frame with a circle around the target and asks whether it is table (4 cm; flat marks do not count) or, with `onto`, inside that object clear of its rim (2.7 cm). Blocked, no usable answer, a failed check or an unverified camera refuse before moving; `check_clear: false` skips; no camera, nothing to check. `locate_object.py --clear-at`, `pixel_of`, `vision_locate.ask_clear`, `object_position.camera_place_clear`, `main._place_clear`. 19 mutants caught; CI mirror 673 + 156.
- **Real camera, no motion** (nothing held, so a pass ends in "nothing is held"; `data/place_clear_check.csv`): the orange stickers were first called objects (prompt fixed, `d70ac78`); the 4 cm circle refused the plate centre even with `onto` (2.7 cm for `onto`, `d9641d6`); then: rim refused, plate without `onto` refused, by the cube refused, table passed, plate centre with `onto` passed. It also caught a plate lookup 25 mm off (the circle reached the sloped edge); fresh lookups agreed with a red-blob centroid within 2 px.
- **Idea:** refine a named object's pixel with the colour blob under it (the plate's red centroid matched Claude within 2 px when Claude was right).

### 5.91 Phase 5: scripted demonstrations in the Nexus simulator (2026-12-05)

- **Setup:** Studio's own Nexus pipeline (`dorobot-studio`, `dorobot-so101-session` built with `cargo +1.97.1 ... --release --locked`, cargo-gpu 0.10.0; the GPU physics is the Dimforge Nexus vendored in `runtime/vendor`, not the separate `dorobot-nexus` RL repo). Python worker `tools/nexus_workflow/worker.py` (capture / train / rollout jobs) in a new venv with `lerobot[feetech,dataset,training]==0.7.0`, torch 2.15 + CUDA 13.2 on the RTX 5090 (LeRobot 0.4.4 lacks `lerobot.configs.video`). Smoke run: one synthetic episode saved as LeRobot v3, 20 ACT steps, one closed-loop rollout with video. Data under `~/Public/so101-nexus-data/`.
- **Demonstrator** (`phase5/scripted_demo.py`): stands in for the leader arm, streaming the six leader values at 50 Hz to the capture's `leader.sock`; the trajectory is the real arm's `so_arm101_node.pick` planner. Each episode is one Studio capture job on a copy of the scene with the cube moved (x 0.17 to 0.25, y −0.15 to −0.04; plate fixed at (0.19, 0.105)); Studio scores it (lift ≥ 25 mm, then settled on the plate) and only successes are saved.
- **Why every grasp failed at first:** Studio loads each URDF collision mesh as one convex hull (`MeshConverter::ConvexHull`, `runtime/src/physics.rs:250`). The fixed jaw is part of the `wrist_roll_follower` mesh, so its hull spans jaw and wrist and fills the space between the jaws as a wedge (inner face sloping ~0.4 m/m from the tip instead of flat at TCP x = 0): the closing jaws squeezed the cube out past the tips, once out of the scene. Sweeps of jaw axis, close/open percent, offset and depth could not fix it. Chart `04_gripper_colliders_hull_vs_split.png`.
- **Fix without changing Studio:** `phase5/split_jaw_colliders.py` writes a copy of the URDF (`model/so101_split_jaws.urdf`) with the fixed jaw and the wrist body as separate collision meshes and the moving jaw in three slabs; each hull then matches the real shape. Visual meshes unchanged.
- **Studio draft PR [#113](https://github.com/dorobot-org/dorobot-studio/pull/113)** (`gary/so101-split-jaw-colliders`, from upstream/main): the same split as `data/so101/collision/` plus `tools/split_so101_jaw_colliders.py`, the URDF's two jaw collision elements, and a runtime test that no `gripper_link` collider reaches into the gap (fails on the old URDF; 33 runtime lib tests and 15 workflow tests pass). Needed for leader-arm teleop in the GUI.
- **Grasp rules in the simulator** (differ from the real arm where the simulator does): the moving jaw opens along TCP −x (the URDF's; the real arm's wrist_roll calibration puts it on −y); the moving jaw's hinge is 75 mm behind its tip, and from −60° its arc pushed the cube forward along the floor, so the approach is −80° (−78 to −70° when the solver's elevation check does not converge, 11 of 100 positions); the jaws close along the cube's faces; fixed jaw half the cube + 5 mm from its middle; close 22 %, open 55 %.
- **A/B, same settings, same 2 positions:** Studio URDF 0/2 (one cube launched out of the world), split colliders 2/2 (lift 77 to 79 mm, on the plate within 4 mm).
- **Collection (`scripted-v1`, seed 1): 58/60 successful** (97 %), 35 s wall per episode, 35 min total. Both failures dropped the cube in transfer after lifting 84 and 96 mm.

- **ACT v1** (`act-scripted-v1`, Studio's settings: chunk 20, one action step, batch 8, no pretrained backbone; 20k steps on the 58 episodes, 17,690 frames): 41 min on the RTX 5090 at ~8 steps/s, peak GPU memory 4.4 GB (3.1 GB for the job), loss 15.3 → 0.001. First held-out rollout: the arm turned the wrist to +2.4 rad, settled at +1.4 rad and never reached the cube. Cause: the demonstrations' grasp roll came in two families 180° apart (45 at −79 to −45°, 15 at +115 to +139°; the smallest turn from READY picked the moving jaw's side), and the policy averaged them. Fix: try all four face-aligned jaw directions (each with the elevation fallback, since the misses were the solver's near-vertical check, 0.1 to 0.6 mm), keep the one nearest wrist_roll −60°, and leave out the corner near the base (x < 0.185, y > −0.07) where only the other family plans (3 of 100). All train and eval positions then grasp at −80 to −44°. Lesson: a scripted demonstrator must be unimodal where the policy cannot tell the modes apart.

- **ACT v2** (`scripted-v2`, seed 2: 55/60 saved, all five failures drops in transfer after a 41 to 106 mm lift; 20k steps on 16,241 frames, 42 min, peak 5.1 GB): every held-out rollout stayed at READY (2/2 before stopping). Cause: each demonstration began with ~24 frames at READY (a 1 s hold in the timeline plus the `go` file touched after recording started), so at READY, with an unchanging image, the label was "stay"; with one action step at a time the state never changed and the policy never left (v1 only moved because the two roll families averaged into a motion). Fix: no hold at the start, and the leader starts when `status.json` says recording (target changes from frame 1, the arm from frame 3); 2/2 test demos succeeded. Collecting `scripted-v3` (same positions), then ACT v3 and the 20-position comparison.

- **Comparison on 20 held-out positions (seed 100, same cube positions for both; `data/phase5_eval_20_positions.csv` in the report folder):**

| Method | Success | Notes |
|---|---|---|
| Scripted `pick_at` (classical planner, ground-truth cube position) | **18/20** | both failures dropped the cube in transfer after lifting 51 and 164 mm |
| ACT v3 (`scripted-v3`: 55/60 saved, 15,094 frames; Studio settings, ResNet18 from random weights; 20k steps, 42 min, peak 4.5 GB) | **0/20** | 10/20 reached the cube and closed (cube pushed up to 117 mm, lifted at most 9 mm); 9/20 left READY briefly or not at all and ended there; 1 stopped short |

  ACT v3 moves to the cube and closes in half the trials but does not place the jaws precisely enough to hold it. Studio's train job always starts the ResNet18 from random weights (`--policy.pretrained_backbone_weights=null`).
- **ACT v4** (`phase5/train_act_direct.py`: the same prepared dataset and Studio arguments, but LeRobot's ImageNet ResNet18 weights and 40k steps; 82 min, peak 4.6 GB, loss 14.2 → 0.000; Studio rollout unchanged): **1/20**. It now leaves READY every time; 17/20 reached the cube and closed, but the descent or the close pushed the cube 2 to 10 cm, mostly outward (+x); one trial lifted it 77 mm and put it on the plate. Chart `05_phase5_act_vs_pick_at.png`.
- **Reading:** with 55 scripted demonstrations, ACT learns the motion (reach, close, lift, carry) but not the millimetre placement a 4 cm cube in 55 %-open jaws needs; the classical planner gets the cube position exactly (here from the simulator; on the real arm from the calibrated camera, 4.8 mm RMS) and succeeds 18/20. More data (or teleop data), temporal ensembling and a longer chunk are the usual next levers; not tried.

### 5.92 Repositories moved; skills PRs recovered (2026-12-13)

- **Node:** `so-arm101-dora-node` now lives at `dorobot-org/so-arm101-dora-node` (the `dorarobotics` repo and our old fork are gone). Its history was rewritten: same code as our #8-#18 plus a README edit, but new SHAs, no PR numbers, and every commit shows 23garyd, including the 8 baseline commits by bobdingAI from 11-23. Our `120e642` (pick planner, #14) is `e115c43` there, same tree. New fork 23garyd/so-arm101-dora-node; local `main` = `83ac6ae`.
- **Skills:** `dorarobotics/octos-robot-skills` (private) was squashed to one clean baseline `a6827c1` on 12-10 (#26; full history archived privately as `nuPylot/octos-robot-skills-archive`), and #21/#22/#24 were closed by mistake. GitHub refused to reopen them (unrelated base history). Recovered as #27/#28/#29: the same 15 commits replayed onto `a6827c1` (one CI conflict: the baseline dropped the agibot job; the node pin step was re-added with `dorobot-org` at `e115c43`). #28 and #29 match #22 and #24 line for line. CI mirror: bridge 156 passed; repo 674 passed, 1 skipped (py3.10, 3.12; #27 alone 616 on py3.11). Fork PRs in this repo do not run CI. Old branches kept; the old PRs link to the new ones.
- **Archives:** both original histories (all branches, PR numbers, original authors) as git bundles in `intern_report_material/history-archive/`.
- **Studio #113:** verified by Bob (33 runtime tests, regression fails on the old URDF, STLs reproduced byte for byte); marked ready for review.
- **Fork PR CI:** Bob enabled "Run workflows from fork pull requests" for the private skills repo; #27/#28/#29 were closed and reopened to trigger it: all green (title check; tests on py3.10, 3.11, 3.12).
- **AISLE #664:** merged `main` (`90dc00a`, 85 commits ahead) into the branch (`e03d6cd`; the three generated files regenerated with `tools/docs_inventory.py` and `tools/benchmark_release.py`, differing from `main` only by this PR's graph), and CI now clones the node from `dorobot-org` at `e115c43` (`bd7ab94`). Local: ruff clean; `pytest -m unit` 2228 passed before one subprocess timeout that fails the same way on unchanged `main` (machine load ~13; a full local run could not finish). GitHub CI all green: unit (1 h 25 min), unit-linux, nano-rust, octos-rust. Still approved and mergeable; waiting for a maintainer.

### 5.93 Real arm again after ten days: regression pick and place (2026-12-16)

- **Setup**: bridge restarted on epyc after the 72 h dora soak (pilot1 P-05) finished, so no other dora dataflow was running. Node checkout now `dorobot-org/so-arm101-dora-node` `83ac6ae` (same code as our #8-#18); skills `local/demo-integration` `2ac146e` (same commits as #27-#29). Arm at rest, torque off, no faults or safety events; the camera found the cube at (0.254, 0.039), where the last bias run left it.
- **Pick** (dry run, confirmed, go): from (0.254, 0.039), fixed jaw down at (0.250, 0.065), grip 8 mm above the table; gripper 17 %, holding.
- **Place** (camera clear check passed, dry run, confirmed, go): target (0.210, −0.100); landed (0.215, −0.104), **6.4 mm** off (dx +5, dy −4). Back at rest, torque off, no safety events.
- The whole stack (agent → MCP → bridge → dora → node → servos) works unchanged after the node moved to dorobot-org.

### 5.94 Other objects: a flat box held, a round box slipped (2026-12-16)

- **Gripper readings pinched by hand** (torque off): 30 mm box side 17.5 %, its 35 mm side 21.9 %, 42 mm round box 27.9 % (the 30 mm cube read 18.9 %): about 0.81 % per mm.
- **Blue flat box, 35 × 30 × 10 mm**, jaws across its 30 mm side (placed with the 35 mm side pointing at the base), `object_height` 0.01, no code change: picked (gripper 20 %), placed at (0.210, 0.060), landed (0.208, 0.062), **2.8 mm**. Two problems in the safety events: **`below_floor`**: the tip went to 2.5 mm above the table (planned 5 mm; floor 5 mm, limit 3 mm). The grasp height is `min(max(8 mm, floor + 3 mm), object_height / 2)`, so a 10 mm object is gripped at 5 mm, on the floor, bypassing the 3 mm margin. **Gripper overload** three times during the carry (cleared each time; node #16 kept the arm usable): held at 20 % against the 14 % goal, 6 % past.
- **`object_width`** (branch `gary/so-arm101-object-width`, `b634245`, on top of #29; not pushed): the close goal moves with the width at 0.806 % per mm from 14 % at 30 mm (3.5 to 4.9 % past each measured object), the fixed jaw comes down the object's half-diagonal plus 5 mm, the holding record keeps width and close goal (place_at carries at it, judges an empty gripper by it, sets the object down half its width from the TCP), and the place clear check widens with the half-diagonal. Default width: no change. 15 new tests; every targeted mutant caught (one equivalent: the dry-run binding, since another width also changes the plan). CI mirror py3.10/3.12: bridge 156, repo 689 passed, 1 skipped. Cherry-picked onto the bridge's `local/demo-integration` (`ad272af`).
- **Red/green round box, Ø 42 × 25 mm**, `object_width` 0.042, `object_height` 0.025: the dry run said "closing the gripper to 23.7 % for 42 mm across"; fixed jaw 34.7 mm from the middle; grip 8 mm above the table. The go closed and lifted with the gripper blocked, then **stopped at `retract_1`: the object was no longer between the jaws**; it ended 59 mm away at (0.285, 0.018), gripper at its 23.8 % goal (empty), no overload, no safety events. Arm returned to rest (planned, confirmed) and torque off. Likely causes, not yet confirmed: a line contact on a cylinder, the grip low (8 mm of 25 mm, centre of mass above it), and only about 4 % past the object.
- **The user saw it lift, then slip out (too smooth), no rolling.** With tape wrapped round the box and **no code change**: located twice at (0.268, −0.022); picked, gripper 27 % (pinched by hand 27.9 %), no overload; carried at the 24 % goal (not the cube's 14 %). The first place target (0.20, −0.02) passed the dry-run check but the go's check refused it (the arm, still over the pick, hid the 49 mm circle from the camera); nothing moved. At (0.210, −0.100): placed, landed (0.216, −0.106), **8.5 mm** (the largest today; the close pushes this box about 14 mm against the fixed jaw first). No safety events. `object_width` works on the real arm.
- **PRs:** `object_width` as [#30](https://github.com/dorarobotics/octos-robot-skills/pull/30) (CI green on py3.10/3.11/3.12). Short objects, decided by the user: **grip on the node's floor rather than refuse** ([#31](https://github.com/dorarobotics/octos-robot-skills/pull/31), `fe1df52`): grip = max(floor, min(max(8 mm, floor + 3 mm), height / 2)); the dry run says when the grip is on the floor and that below_floor may be reported; an object whose top is under 3 mm above the grip is refused. 7 new tests, 4 mutants caught; CI mirror 696 passed (py3.10 mypy crashed once on a shared cache when run in parallel; clean alone). Both cherry-picked onto the bridge's `local/demo-integration` (`ad272af`, `4dcb89f`).
- **Still open:** a higher grip for tall objects; more friction or squeeze for smooth round ones.

### 5.95 Cluttered table: "put the round box into the red plate" (2026-12-16)

- **Scene**: red plate (Ø 11 cm), the round box (Ø 42 × 25 mm, taped), the black cube, the blue flat box, two yellow toys, two pens. The calibrated search area (screenshot 71) is about the plate plus the round box: the cube and blue box first lay about 3 cm past its far edge, and the toys and the blue box later just past its right edge. Named lookups there were refused ("outside the search area") even though the model found the right object.
- **Named lookups**: no mix-ups among seven objects. Inside the area every object agreed within 1 mm between two lookups (cube, round box, plate). One later lookup of "the round red box" while it sat in the plate returned the plate area; the more specific "the round box with green dots" was used after that.
- **Pick near neighbours (known gap)**: `pick_at` picks the fixed jaw's side by the shorter wrist turn and checks nothing around the grasp. The moving jaw opened toward a yellow toy about 5 to 6 cm away, so the user moved the toy and the blue box to about 10 cm, checked on a camera frame, before the go. Adding a neighbour check (or a side choice away from neighbours) is open.
- **Runs** (`object_width` 0.042; place `onto` "the red plate", `surface_height` 0.006):
  1. Picked (27 %), placed in the plate, confirmed by the user; landed in the plate. (A later snapshot looked wrong only because the user had already moved the box back.)
  2. Demo run, the user filming, authorised to run without a "c" per step (dry runs still before every go, stop on any failed check): picked (27 %); the place dry run's camera check passed, but **the go's check refused** ("the rim of the red plate on the right side"). Stopped; on the user's choice (C) the box was set down on the table instead (dry run, go, no events).
  3. Retake: the user confirmed the plate was empty and the place ran with `check_clear: false`; picked (27 %), placed, landed (0.239, 0.041), **about 2 mm** from the plate's centre. No safety events.
- **Finding, #30's clear radius**: inside a plate the check circle grows with the half-diagonal, 27 → 36 mm for 42 mm; in an 11 cm plate that reaches the rim and the model's answer flips between runs. A round object's footprint is its radius (21 mm) whatever its turn, so the half-diagonal over-widens it. Possible fix: widen `onto` by the footprint (half the width plus a few mm), or take the object's shape. Not done yet.

### 5.96 Review of #27/#28/#29 fixed and merged; #30/#31 rebased (2026-12-16/17)

- **Review**: Bob requested changes on all three. Every item was fixed, with a test each, and every fix was reverted once to confirm a test fails. #27 `f309a78`, #28 `ebbd522`, #29 `3b5225f` + `90f1454`. The main points:
  - **Before a go claims its dry run**: `object_height`, `surface_height` and `object_width` are checked first, and so are the place arguments and the held object. A bad value takes no motion lease, leaves the valid dry run in place, and costs no camera frame or vision call.
  - **Bound into the dry run**: `check_clear` and `onto` are part of the dry-run record, so a go cannot drop the camera check or change the target.
  - **One place entry point**: the clear check moved into `pick_place.run_place_tool`, so the skill and `pick_place.py place_at` on the command line run the same checks.
  - **Whole-circle check**: the circle's four extreme points must be in the image and in the search area, and its middle must not be in an excluded area. `object_position` now forwards the camera's `--include` / `--exclude` (Bob caught that it did not, so that part never ran on the real path).
  - **Robustness**: strict JSON with no `Infinity`; damaged holding records are refused; capabilities are read once per call (3 → 1); the jaw-side fallback checks the other side; the vision call has a 30 s timeout and 1024 `max_tokens`.
- **Merged** 2026-12-17 (squash): #27 `ced57bb`, #28 `f95d6e3`, #29 `242eceb`. Main's tree equals the reviewed #29 branch.
- **#30/#31** rebased onto main (`e5a9606`, `056be28`; same trees as before). #30 now shows only its own two commits.
- **Bridge**: the running bridge still uses the old `local/demo-integration`, built on the pre-reset history. `local/demo-integration-v2` = the #31 branch; for so-arm101 the bridge code, manifest and dataflow are the same. Switch to it at the next bridge restart.

---

## 6. Next steps

1. Merge remaining open PRs (`octos-robot-skills` #27/#28/#29 merged 12-17; #30/#31 open; `moxin-org/AISLE` #664, whose CI needs the `dorobot-org` node URL; Studio #113).
2. Real-robot robustness sweep: positions (5.87), plate positions and bias (5.88), turned cube (5.89) and a clear-target check (5.90) done; still to do: other object sizes (the close goal and width are measured for the 3 cm cube only).
3. Phase 5 (5.91): scripted `pick_at` 18/20 vs ACT 0/20 (Studio settings) and 1/20 (ImageNet backbone, 40k steps) on 20 held-out positions. Next: leader-arm teleop data in the Studio GUI once Studio #113 is merged; optionally more demonstrations, temporal ensembling, a longer chunk.
