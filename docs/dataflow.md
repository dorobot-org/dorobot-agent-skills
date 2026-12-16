# Dataflow: from an MCP call to the SO-101 servos

Phase 0 step 4 deliverable. Traced by reading the code at these commits (2026-11-25):
octos-robot-skills `034600f`, so-arm101-dora-node `f157493`, AISLE `34a2b5f`.
File references are relative to each repo.

There are two ways a motion request reaches `so_arm101_node/node.py` (a third simulation path, Studio's Nexus, does not use the node; see C):

- **A. Runtime path** (Claude Code / OctOS → bridge → node → real or simulated servos). This is what Phase 4 uses.
- **B. AISLE evaluation path** (planner → node → budget-guard → Genesis), the path reproduced in steps 2–3. Same node code, different transport and clock.

Safety checks are numbered **S1–S16** in both diagrams and explained in the table below.

---

## A. Runtime path: MCP → bridge → node → servos

Dataflow `octos-robot-skills/dataflows/so-arm101-bridge.yaml`: two dora nodes, `bridge` and `so101`, both run through `dataflows/venv-python` (the bridge venv).

```mermaid
flowchart TD
    CC["Claude Code<br/>MCP client"] -- "HTTP POST /mcp<br/>tools/call {name, arguments}" --> MCP
    OC["octos / curl"] -- "POST /tools/{verb} {args}" --> HTTP

    subgraph BR["bridge node (octos_spec_bridge, port 8773)"]
        MCP["mcp_server.py<br/>FastMCP tool handler<br/>S1 tier filter on tools/list"]
        HTTP["http_api.py<br/>/healthz, /tools, /tools/{verb}<br/>S1 tier filter on /tools"]
        DISP["dispatcher.call_tool<br/>S2 advert gate · S3 verb gate<br/>S4 tier gate · S5 30 s timeout"]
        TR["translator.py<br/>tool call → SPEC cmd_request envelope<br/>(request_id = uuid4)"]
        DL["dora_loop.py<br/>publish cmd_request<br/>resolve pending future by request_id"]
        HB["heartbeat.py<br/>S6 robot.heartbeat every 0.5 s"]
        SC["state_cache.py<br/>latest state + 128 safety events"]
        MCP --> DISP
        HTTP --> DISP
        DISP --> TR --> DL
        HB --> DL
    end

    DL == "bridge/cmd_request<br/>(JSON in pa.array)" ==> PUMP

    subgraph NODE["so101 node (so_arm101_node)"]
        PUMP["runtime.Pump.on_request<br/>S7 envelope parse · target filter · NOT_READY"]
        CTRL["node.So101Controller.handle<br/>resets heartbeat clock<br/>S8 estop latch · S9 busy · S10 torque on"]
        LIM["motion.check_target S11<br/>motion.check_tcp_floor S12<br/>Trajectory.plan S13"]
        TICK["tick (dora/timer/millis/20)<br/>So101Controller.tick → _advance<br/>S14 tracking 20° · S15 settle / NOT_REACHED<br/>S16 heartbeat watchdog 1 s"]
        ARM["arm.SoArm101.write_goal<br/>degrees → raw ticks (calibration)"]
        PUMP --> CTRL --> LIM
        LIM -- "motion queued, reply later" --> TICK
        TICK -- "every 20 ms: trajectory sample" --> ARM
    end

    ARM -- "feetech.sync_write<br/>Goal_Position (addr 42, 2 B), broadcast" --> BUS["Feetech STS3215 bus<br/>/dev/ttyACM0 @ 1 Mbaud<br/>(sim.py SimulatedServos when SO101_BACKEND=sim)"]
    BUS -. "Present_Position (addr 56) reads" .-> TICK

    TICK -- "so101/cmd_response (when settled or refused)" --> DL
    TICK -- "so101/state (10 Hz)" --> SC
    TICK -- "so101/safety_event" --> SC
    PUMP -- "so101/capabilities (2 s for 10 s, then 30 s)" --> DL
    DL -- "future.set_result → tool result" --> DISP
```

**One `move_to_joint_state` call, step by step**

1. Claude Code sends MCP `tools/call` to `http://127.0.0.1:8773/mcp`. The tool only exists if its tier is within `MAX_ALLOWED_TIER` (S1).
2. `dispatcher.call_tool` runs the gates (S2–S4), wraps the call in a SPEC `cmd_request` envelope (`translator.py`), registers a future under its `request_id`, and publishes it on dora output `cmd_request`. The HTTP/MCP handler blocks on that future for up to `CMD_TIMEOUT_S` = 30 s (S5).
3. The `so101` node receives input `cmd_request` (wired from `bridge/cmd_request`). `Pump.on_request` parses it (S7) and calls `So101Controller.handle`.
4. `handle` treats any request as a heartbeat, then `_move_to_joint_state` → `_start_motion` runs S8–S13 **before anything moves**. A refusal returns at once as a `cmd_response` with `ok: false` (`ESTOPPED`, `CONTROLLER_BUSY`, `NOT_ENABLED`, `LIMIT_VIOLATION`, `INVALID_PARAMS`).
5. If accepted, `handle` returns `None` (no reply yet) and a `Trajectory` is stored.
6. Every 20 ms the `tick` input fires `So101Controller.tick` → `_advance`: read `Present_Position`, check tracking error (S14), sample the cosine-eased trajectory, and `arm.write_goal(command)` (`node.py:460`) converts degrees to raw ticks and `sync_write`s `Goal_Position` to all servos of the arm in one broadcast packet.
7. When commanding is done, the motion settles (S15) and the node emits `cmd_response` `ok: true` (or `NOT_REACHED` / `TRACKING_ERROR`). The bridge's dora loop matches `request_id`, resolves the future, and the MCP tool returns the JSON `data`.

---

## B. AISLE evaluation path (steps 2–3)

Graph `aisle/graphs/spec_so101_pick.yaml`. The same `So101Controller` runs inside `aisle/src/aisle/nodes/spec_so101.py` with the `aisle` backend: no bridge, no MCP, no serial bus. Every node is an ADR-30 lockstep participant; topic names below are the trace files from run `20261125-185653-0b3b41`.

```mermaid
flowchart TD
    GEN["dora-genesis<br/>(physics, owns the scene)"] -- "poses" --> OP["oracle-pose"]
    TSM["task-state-machine"] -- "target_request" --> OP
    OP -- "target_pose" --> GP["grasp-planner-topdown"]
    GP -- "grasp_pose" --> PL["spec-so101-planner<br/>StagedPlan → waypoints<br/>(≤ 8° joint travel per hop)"]
    PL == "cmd_request<br/>enable_torque, move_to_joint_state" ==> SN["spec-so101<br/>So101Controller, aisle backend<br/>S7–S15 (S16 off: no bridge)"]
    SN -- "cmd_response (episodic back-edge)" --> PL
    GEN -- "joint_state (rad)" --> SN
    SN == "joint_cmd (rad, Float32[6])<br/>gripper_cmd ([0,1])" ==> BG["budget-guard<br/>S17 position clamp · S18 velocity clamp<br/>S19 workspace (FK) · S20 gripper rate"]
    BG == "joint_cmd_safe · gripper_cmd_safe" ==> GEN
    BG -- "violation" --> TSM
    GEN -- "oracle_state" --> VER["verifier-oracle"]
    VER -- "episode_result" --> RC["rollout-client"]
    RC -- "episode_goal" --> TSM
    RC -- "reset" --> RS["reset"] -- "bridge_reset" --> GEN
    RS -- "reset_done → cancels moves (PREEMPTED)" --> SN
    TB["turn-barrier"] -- "turn / turn_commit" --> GEN
    SN -. "turn_done (every participant)" .-> TB
```

Differences from path A:
- **Transport**: `aisle.turn_node.Node` replaces the dora Node; outputs go through `aisle.topics.make_sender` (TC-2 `seq`).
- **Clock**: the controller's clock is the turn's `sim_time_ns`, so 30 °/s, the settle timeout and staleness are in simulated seconds.
- **Servo write**: `aisle.AisleArm.write_goal` (`so_arm101_node/aisle.py:154`) queues a full joint vector in radians on `joint_cmd` instead of writing `Goal_Position`.
- **No bridge**: S1–S6 do not exist here. The planner talks SPEC directly, and the heartbeat watchdog (S16) is disabled.
- **Extra guard**: AISLE's frozen `budget-guard` (S17–S20) sits between the node and the physics. In the 10-episode run it clamped **0 of 29806** joint commands, because the node's own checks (S11, S12) already keep commands inside AISLE's limits.
- **Reset**: `reset_done` makes the node cancel the move in flight → the 9 `PREEMPTED` responses seen in step 3.

---

## C. Studio Nexus path (Phase 5, added 2026-12-16)

Dorobot Studio's SO-101 cube-to-plate scene, used in Phase 5 to record demonstrations, train ACT and compare it with the planner (notes 5.91). The robot node is **not** in this path: Studio's own runtime sets joint targets. What it shares with A and B is the pick planner, `so_arm101_node.pick`, which generated the scripted demonstrations.

```mermaid
flowchart LR
    SRC["leader input, 50 Hz<br/>scripted demonstrator (so_arm101_node.pick)<br/>or the physical leader arm"] -- "6 values: 5 joints (deg), gripper (%)<br/>leader.sock" --> SES["dorobot-so101-session<br/>(Studio runtime, Rust)<br/>Nexus GPU physics"]
    SES -- "frames at 20 Hz: camera RGB,<br/>joints, cube and plate poses" --> W["tools/nexus_workflow/worker.py<br/>capture: score the take,<br/>save as LeRobot v3"]
    W -- "saved episodes" --> T["train: lerobot ACT<br/>(chunk 20, batch 8)"]
    T -- "checkpoint" --> R["rollout: ACT closed loop<br/>video, score"]
    R -- "joint targets" --> SES
```

Differences from A and B:
- **Controller**: none of the node's code runs; the session maps degrees to radians and gripper percent to the joint range and drives the joints itself. Its results say nothing about the node's safety checks.
- **Safety checks**: S1 to S20 do not exist here. The capture scores each take instead (cube lifted ≥ 25 mm, then settled on the plate).
- **Time**: real-time capture, each 20 Hz frame advances physics 5 × 0.01 s; not AISLE's deterministic lockstep.
- **Robot model**: the URDF is loaded through Rapier, so collision shapes are decided there (see "Where Nexus comes from").

### Genesis and Nexus compared

| | Genesis (in AISLE) | Nexus (in Studio) |
|---|---|---|
| Where | AISLE's physics node `dora-genesis` | Studio's GPU physics, vendored in `dorobot-studio/runtime/vendor` |
| Robot code that runs | The real node: `So101Controller` with the aisle backend, plus AISLE's planner and budget guard | Studio's runtime sets joint targets; no node code |
| Time | Lockstep turns in simulated time: same seed, same result | Real-time capture: 20 Hz frames of 5 × 0.01 s steps |
| What the sim provides | Exact object poses (oracle) and an episode verdict | Camera images, joint state and object poses, saved as LeRobot datasets |
| Used for | Checking control code before the real arm: Phase 0 baseline 10/10 (0 of 29,806 commands clamped); Phase 3 pick planner 10/10, 0 guard violations | Learning: record demonstrations (scripted or leader arm), train ACT, replay closed loop; planner 18/20 vs ACT 0 to 1/20 |
| Question it answers | Is this code correct and safe before it runs on the arm? | Can a learned policy do the task, and how does it compare with the planner? |
| Limit found | Its grasp passed 10/10, but it did not show the real arm's sag (about 8 mm), the fixed jaw pushing the cube, or the gripper overload | One convex hull per collision mesh filled the gap between the jaws; nothing could be held until the jaw colliders were split (Studio #113) |

Both are needed: AISLE runs the node's own code with exact poses and repeatable results, so a failure points at a line of code; Nexus renders images and records, trains and replays policies, which AISLE's evaluation does not do.

### Where Nexus comes from

- **Upstream**: Nexus is a GPU physics engine by Dimforge, the open-source team behind the Rapier physics engine. Studio copies its source into the repository instead of taking it from a package registry.
- **In Studio**: `dorobot-studio/runtime/vendor/nexus`, beside its dependencies `khal` and `vortx`. `vendor/provenance.json` pins the upstream revisions: nexus `ca2cc91d6a3c`, khal `57ad7b6badd5`, vortx `e7b9add21702` (all from `github.com/dimforge`), and notes that only runtime Rust sources were copied, with the engine code unchanged.
- **Inside**: crates `nexus3d`, `nexus_rbd3d` (rigid-body dynamics), `nexus_viewer3d` and others. GPU shaders are compiled with cargo-gpu (rust-gpu), which is why building the session needed cargo-gpu 0.10.0.
- **Relation to Rapier**: the robot is first loaded from the URDF into a Rapier world with `rapier3d-urdf`, then converted for the GPU by Nexus. Collision shapes are therefore decided at the Rapier load: every collision mesh becomes one convex hull (`MeshConverter::ConvexHull` in `runtime/src/physics.rs`), which is where the gripper wedge came from. Nexus's shape conversion has no compound shape, so Rapier's convex decomposition (which produces one) cannot be used; the fix splits the jaw meshes into several convex pieces in the URDF instead.
- **Use in this project**: the `dorobot-so101-session` program links Nexus; `tools/nexus_workflow/worker.py` runs it for its three job kinds: capture, train and rollout.
- **Not to be confused with** `dorobot-org/dorobot-nexus`: a separate reinforcement-learning project, not this physics engine, and not used here.

---

## Safety checks

| # | Where | What it does | On failure |
|---|---|---|---|
| S1 | bridge `mcp_server.py:145`, `http_api.py:96` | Verbs above `MAX_ALLOWED_TIER` (dataflow: `safe_motion`) are left out of `tools/list`; `emergency_override` verbs always listed | Model never sees the tool |
| S2 | bridge `dispatcher.py:90` | No capabilities advert yet | `ADVERT_PENDING` (HTTP 503) |
| S3 | bridge `dispatcher.py:95` | Verb not in the advert | `VERB_UNKNOWN` (404) |
| S4 | bridge `dispatcher.py:102` | Tier gate again at call time; a verb with no tier counts as `full_actuation` (fail-closed) | `TIER_NOT_ALLOWED` |
| S5 | bridge `dispatcher.py:116` | No `cmd_response` within `CMD_TIMEOUT_S` (30 s) | `BRIDGE_TIMEOUT` (504) |
| S6 | bridge `heartbeat.py:90` | Sends `robot.heartbeat` every `heartbeat_timeout_ms / 2` (0.5 s) so S16 does not fire while the bridge is alive | — |
| S7 | node `runtime.py:157–162` | Malformed envelope; request for another `robot_id` ignored; AISLE backend not ready | `INVALID_PARAMS` / dropped / `NOT_READY` |
| S8 | node `node.py:345` | Estop is latched until `clear_estop` | `ESTOPPED` |
| S9 | node `node.py:353` | One motion per arm at a time | `CONTROLLER_BUSY` |
| S10 | node `node.py:355` | Motion needs `enable_torque` first (which sets goal := present, `arm.py:138`, so enabling never jumps) | `NOT_ENABLED` |
| S11 | node `motion.py:46` (`node.py:357`) | Target finite and inside calibrated range minus 5° margin; rest pose always allowed | `LIMIT_VIOLATION` |
| S12 | node `motion.py:82` (`node.py:360`) | FK (`kinematics.py`, official URDF) on 24 samples of the joint path: TCP must stay ≥ 5 mm (`TCP_Z_FLOOR_M`, 2 mm tolerance); staying level or rising is never refused | `LIMIT_VIOLATION`, nothing moves |
| S13 | node `motion.py:134` | Speed capped at `MAX_SPEED_DEG_S` (30 °/s, hard ceiling 90 °/s, `motion.py:24`); cosine ease sized on peak speed | — |
| S14 | node `node.py:448` | During motion, any body joint lagging its last command by > 20° → write goal := present and stop | `TRACKING_ERROR` + `tracking_error` safety event |
| S15 | node `node.py:481` | After commanding, joints must settle within 2° in 1.5 s, else hold where stopped | `NOT_REACHED` + `not_reached` event |
| S16 | node `node.py:435` | While moving, no request of any kind for > 1 s (`HEARTBEAT_TIMEOUT_MS`) → estop (hold, or torque off with `ESTOP_ACTION=torque_off`) | `ESTOPPED` + `watchdog_timeout` event |
| — | node `node.py:294` | `disable_torque` refused unless near rest (±10°), because a limp arm falls | `NOT_AT_REST` |
| — | servo, `arm.py:88`, `arm.py:112` | Startup: EEPROM offsets/limits must match the calibration file; gripper torque and current capped (`Max_Torque_Limit` 500, `Protection_Current` 250) | Node refuses to start |
| S17–S19 | AISLE `budget_guard.py:192` with `env/limits.toml` `[embodiment.so101]` | Joint position bounds, per-step velocity (10 rad/s × 10 ms, line 227), end-effector workspace AABB (z ≥ 5 mm, line 271) | Clamped (never dropped) + `violation` |
| S20 | AISLE `budget_guard.py:281` | Gripper range and rate | Clamped + `violation` |

---

## Things I noticed while tracing

1. **The node does not check tiers or the `cmd_token`.** Tier enforcement lives only in the bridge (S1, S4). Anything that can publish on the node's `cmd_request` input (like the AISLE planner) skips it. Fine inside a dataflow we control, but it means the bridge's `MAX_ALLOWED_TIER` is the only tier boundary.
2. **Any request feeds the watchdog**, not only `robot.heartbeat` (`node.py:215`). A client that keeps calling `get_joint_state` keeps a move alive even if the bridge's heartbeat thread died.
3. **The MCP tool list is built once at bridge start-up** (`mcp_server.py` → `_register_advert_verbs`), and `__main__.py` does not wait for the advert. In my run the advert arrived about 1 s before the MCP server was built. If the node starts slowly (real serial bring-up reads every servo's EEPROM), MCP could come up with only `get_state` and `get_recent_safety_events`; HTTP `/tools` is unaffected because it reads the advert per request. A risk from reading the code, not observed.
4. **`PRESENT_LOAD` (addr 60) is already defined in `feetech.py`** but never read; `Present_Current` (addr 69) is not defined yet. Both are Phase 1 step 3.
5. **Two separate 5 mm floors agree**: the node's S12 (`TCP_Z_FLOOR_M`) and AISLE's guard workspace z-min (`limits.toml`), on the same URDF chain. That is why S19 never fired in step 3.
