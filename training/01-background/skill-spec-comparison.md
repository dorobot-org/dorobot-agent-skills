# Google's skill spec compared with our SPEC skill spec

Using Google's `so101-calibration` against our `so-arm101` skill.

- Google: https://github.com/google-deepmind/robotics-antigravity-plugin/tree/main/plugins/robotics/skills/so101-calibration (compared at commit `3dde338`, plugin version 0.1.12)
- Ours: `octos-robot-skills` `skills/so-arm101/SKILL.md`, `skills/so101/` (`manifest.json` + `main`), and `so-arm101-dora-node`'s `plugin.yaml` and `so_arm101_node/node.py`

## The short answer

The two kinds of skill sit at different layers. They complement each other rather than compete:

- **Google's skills are operating procedures**: they tell a coding agent what to do step by step. The agent runs scripts in a terminal, and the scripts drive the hardware directly.
- **Our skills are runtime interfaces**: they tell an agent which actions it can call. The actions are executed by a long-running device node, which applies the safety checks for every caller.

## Structure

| | Google `so101-calibration` | Our `so-arm101` (SPEC skill) |
|---|---|---|
| Files | `SKILL.md` + `scripts/` (4 Python scripts, about 1900 lines) + `references/` (reference material, loaded on demand); the plugin layer adds `plugin.json`, `rules/`, `sidecars/` | `SKILL.md`; optional `manifest.json` (tool schemas) and `main` (composite actions); on the device side, the SPEC node's `plugin.yaml` plus its runtime capabilities advert |
| What the frontmatter holds | `name`, `description` (with triggers like "use only after Stage 3" and "do not use for…"), `metadata.publisher` | Operational data: `version`, `robot_type`, `required_safety_tier`, `hardware_requirements`, and five executable command blocks: `preflight`/`init`/`ready_check`/`shutdown`/`emergency_shutdown` |
| What the body holds | **A step-by-step procedure**: Step 0 check the fixed camera → A place and detect markers → B probe the table height in 3 mm steps → C fit a 3×4 projection matrix → acceptance (reprojection error ≤ 8 px, localization error < 3 mm) | **Calling instructions**: units (degrees, gripper percent open), call order (read state, then enable torque, then move), and each action's parameters |
| Who executes it | The coding agent runs scripts in a terminal | A long-running dora node; the agent calls actions through the bridge over HTTP or MCP |
| How it reaches the hardware | Scripts `import lerobot` and open the serial port themselves (`SerialMotorsBus`, `robot.send_action`) | Only the device node holds the serial port; no caller can go around the node |
| Output | Files (`z_table_m`, projection matrix M, annotated images) and a six-part stage report | Structured `cmd_response`, a state stream, safety events |
| Simulation and real robot | The calibration skill targets the real robot only; the sim-to-real bridge lives in a separate `mujoco-playground` skill | One skill; switch with `SO101_BACKEND` (real robot, simulation or AISLE) |

## Safety mechanisms

Google's rules R1–R16 are in `so101-bringup/references/safety_rules.md` and are enforced by `so101_common.py`, shared by all scripts. Ours are enforced by the device node.

| | Google | Ours |
|---|---|---|
| Human confirmation before motion | A person must say "go" before every real-robot motion (R1) | Left to the caller; the bridge's `MAX_ALLOWED_TIER` caps the highest safety tier an agent can call |
| Dry run first | `--dry-run` is mandatory first, checking joint ranges and TCP height (R2) | **None**; TCP height and joint ranges are checked only at execution time, and failing moves are refused |
| Abort | Type `q` + Enter or press Ctrl-C; the arm retraces its path (R3) | `robot.estop` holds in place; a heartbeat timeout stops automatically |
| Speed | Default 30°/s, ceiling 90°/s (R5) | Default 30°/s (Google's default, credited in NOTICE) |
| Height floor | 5 cm below the base plane is the hard floor | 5 mm above the table, checked along the whole path with forward kinematics |
| Protection during motion | While probing down, load and sag are monitored to detect contact | Tracking error above 20° stops in place; an unreachable target stops at the current position |
| Recording | Every motion is recorded on video (R7) | **None** |
| Drift check | The camera image is compared with a reference scene (R10) | **None** |

## Strengths of each

**Google's approach**
- The procedural knowledge is very detailed. How to place markers by hand, which part of the table to clear, acceptance criteria, report format: an agent can walk a person through it step by step.
- The "use for…" and "do not use for…" lines in `description` help the agent decide when to call the skill.
- Dry runs, recordings and stage reports leave evidence for every step.

**Our approach**
- Safety checks do not depend on the agent following a procedure: whether the caller is OctOS, Claude or a script, the node applies the same checks.
- One interface drives both simulation and the real robot, so AISLE can evaluate the exact code that runs on the real robot.
- Several clients can share one robot over MCP.

## What this means for phase 1 (porting calibration)

Copying `so101-calibration` straight in would run, but the scripts open the serial port directly, bypassing our node's safety protection; and the serial port can only be held by one process at a time, so they would conflict with the long-running node. Suggested way to port:

1. **Keep the procedure**: keep Google's `SKILL.md` steps and acceptance criteria, and credit the source (Apache 2.0) in `NOTICE`.
2. **Route hardware access through our actions**: read state with `get_joint_state`, move slowly with `move_to_joint_state`, and `disable_torque` before a person touches the arm.
3. **Add two capabilities to the node**:
   - **Servo load readings**: Google's table-height probe detects contact from `Present_Load` and sag; our `get_joint_state` currently returns only position, torque on/off and whether the arm is moving.
   - **A `dry_run` parameter**: add it to motion actions; it only validates, returning the planned path and the lowest TCP point, without moving.
4. **Adopt Google's practices in return**:
   - Say when to use and when not to use the skill in our `SKILL.md` `description`.
   - Add a `references/` folder so long explanations load on demand.
   - Full-motion recording and the stage-report format could become recommended items in the SPEC spec.

Ported this way, the calibration procedure matches Google's while the safety checks are still enforced by our node. Items 3 and 4 can serve directly as concrete phase 1 tasks.

## See for yourself

```bash
git clone --depth 1 https://github.com/google-deepmind/robotics-antigravity-plugin
cd robotics-antigravity-plugin/plugins/robotics
cat skills/so101-calibration/SKILL.md
cat skills/so101-bringup/references/safety_rules.md
grep -n "lerobot" skills/so101-calibration/scripts/so101_common.py
```

Compare with ours: `octos-robot-skills/skills/so-arm101/SKILL.md`, `octos-robot-skills/skills/so101/manifest.json`, `so-arm101-dora-node/plugin.yaml`, `so-arm101-dora-node/so_arm101_node/node.py` (`_get_joint_state`, `_advance`).
