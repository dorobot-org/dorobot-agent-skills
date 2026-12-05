# Learning path

Ordered by development phase (Phases 0–5). In each phase read the "Required" items first and consult the "Optional" items as needed. Each item is described in detail in the `README.md` of its folder.

## Phase 0 — System overview and simulation baseline

Goal: trace how one MCP action call reaches the arm servos, and reproduce the 10-episode SPEC pick-and-place evaluation in AISLE.

Required
- [Background] Dorobot embodied-agent architecture overview and comparison with Google's Antigravity Robotics Plugin → [`01-background/README.md`](01-background/README.md)
- [Background] Google's skill spec compared with our SPEC skill spec → [`01-background/skill-spec-comparison.md`](01-background/skill-spec-comparison.md)
- [Background] What the robot looks like after P0 → [`01-background/p0-outcomes.md`](01-background/p0-outcomes.md)
- [Website] dora-rs introduction: dataflow, nodes, Python API → [`03-websites/README.md`](03-websites/README.md#runtime-and-simulation)
- [Website] Model Context Protocol concepts → [`03-websites/README.md`](03-websites/README.md#agents-and-tool-calling)
- [Repo] `octos-robot-skills` README and `docs/ADDING_HARDWARE.md` (the SPEC-VENDOR-NODE-V1 spec) → [`04-repos/README.md`](04-repos/README.md)
- [Repo] `so-arm101-dora-node` README → same place
- [Repo] AISLE `docs/physical-ai-primer.md`, `docs/getting-started.md`, `docs/glossary.md`, ADR-30 (lockstep) → same place

Optional
- [Paper] SayCan: the model chooses among bounded skills; the prototype of our runtime approach
- [Paper] Code as Policies: the model writes the control program directly; where Google's approach comes from
- [Paper] Gemini Robotics: the model capabilities behind Google's approach

## Phase 1 — Camera calibration (read-only, arm stationary)

Goal: intrinsics for the overhead and wrist cameras; eye-to-hand calibration of the overhead camera.

Required
- [Paper] Zhang 2000, the standard camera calibration method
- [Paper] Tsai & Lenz 1989, hand-eye calibration
- [Website] OpenCV camera calibration tutorial, `calibrateHandEye` docs
- [Website] `skills/so101-calibration` in Google's plugin (the reference to port)
- [Background] Google's skill spec compared with our SPEC skill spec → [`01-background/skill-spec-comparison.md`](01-background/skill-spec-comparison.md)
- [Repo] `so-arm101-dora-node` `docs/bring-up.md` (real-robot power-up and safety procedure)

## Phase 2 — Object localization

Goal: a vision model or baseline colour locator finds the target in the overhead view and projects it onto the table plane to get 3D coordinates; in simulation the same code reads rendered images.

Required
- [Website] `skills/rgb-object-localization` in Google's plugin
- [Website] Docs for candidate vision models (Claude, Qwen-VL, DeepSeek, or Gemini)
- [Repo] AISLE ADR-74 (PEAR, closed-loop vision)

## Phase 3 — IK and `pick_at` (simulation first)

Required
- [Repo] AISLE `src/aisle/nodes/ik_trajectory.py` (staged grasp planner), `spec_so101_planner.py`
- [Repo] `so-arm101-dora-node` `kinematics.py`, `motion.py`, `node.py`
- [Website] Genesis and MuJoCo docs

Optional
- [Website] `skills/motion-planning` in Google's plugin

## Phase 4 — Real-robot grasping (supervised)

Required
- [Repo] `so-arm101-dora-node` `docs/bring-up.md`
- [Repo] `octos-robot-skills` `docs/RUNNING_SO101.md`, `docs/mcp-clients.md`

## Phase 5 — Imitation-learning comparison (optional, after P0)

Goal: train an ACT policy on the same pick-and-place task and compare it with the classical `pick_at` approach under the same evaluation.

Required
- [Paper] ACT: the method Studio uses for imitation-learning training
- [Website] LeRobot SO-101 docs and code → [`03-websites/README.md`](03-websites/README.md)
- [Repo] The "Leader-driven Nexus collection, training and inference" section of the `dorobot-studio` README, and `docs/PLUGINS.md`

Optional
- [Paper] SmolVLA: the vision-language-action model used in AISLE's SO-101 evaluation (`graphs/eval_vla_smolvla_so101_lockstep.yaml`)

## Later

- [Paper] Chaumette & Hutchinson 2006, visual servoing (for P2 fine alignment)
