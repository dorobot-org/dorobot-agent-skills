# Related repositories and key code

Key repositories and source files referenced by the SO-101 embodied-agent stack.

Entry template (copy to the end of the matching repo section when adding one):

```
- `relative path in repo`: one sentence. Phase: 0–5 / later.
```

---

## so-arm101-dora-node (SO-101 vendor node)

GitHub: https://github.com/dorarobotics/so-arm101-dora-node

- `README.md`: node overview, the three backends (`serial` real robot, `sim` simulation, `aisle` AISLE lockstep), environment variables, and the `so-arm101` CLI. Phase: 0
- `docs/bring-up.md`: step-by-step real-robot power-up and safety rules. **Follow it every time before moving the real robot.** Phase: 1, 4
- `plugin.yaml`: the SPEC-VENDOR-NODE-V1 capability declaration, listing every action and its safety tier. Phase: 0
- `so_arm101_node/node.py`: the controller: validation, interpolation, tracking-error protection, motion leases, and stopping in place when a target is unreachable. Phase: 3
- `so_arm101_node/motion.py`, `kinematics.py`, `pick.py`: trajectory interpolation, speed limits, forward/inverse kinematics, TCP height floor, and staged pick/place planning. Phase: 3
- `so_arm101_node/feetech.py`, `calibration.py`: Feetech STS3215 servo bus protocol and LeRobot calibration format. Phase: 1

## octos-robot-skills (unified skills repo)

GitHub: `dorarobotics/octos-robot-skills`

- `README.md`: structure of the skills repo and supported robots. Phase: 0
- `docs/ADDING_HARDWARE.md`: **the SPEC-VENDOR-NODE-V1 spec** and steps to add a new robot. Phase: 0
- `bridge/README.md`: `octos_spec_bridge`, which exposes a SPEC node's actions and skill tools as HTTP `/tools/<verb>` and MCP `/mcp`. Phase: 0
- `docs/mcp-clients.md`: how MCP clients connect to the bridge and how the safety-tier ceiling `MAX_ALLOWED_TIER` works. Phase: 0, 4
- `docs/RUNNING_SO101.md`, `skills/so-arm101/SKILL.md`, `dataflows/so-arm101-bridge.yaml`: the SO-101 skill and the dataflow that starts it (bridge port 8773). Phase: 4
- `docs/DEPLOYMENT.md`: components required to deploy OctOS on dora. Phase: later

## AISLE (evaluation and lockstep simulation)

GitHub: https://github.com/moxin-org/AISLE

- `docs/physical-ai-primer.md`: Physical AI concept primer. Phase: 0
- `docs/getting-started.md`, `docs/glossary.md`, `docs/architecture.md`: getting started, glossary, and architecture. Phase: 0
- `docs/development-workflow.md`, `docs/contributor-wiki.md`: commit conventions, frozen set, and review process. Phase: 0
- `docs/decisions/ADR-30.md`: lockstep simulation turns and deterministic replay. Phase: 0
- `docs/decisions/ADR-66.md`, `ADR-71.md`: hardware priority and engine roadmap. Phase: 0
- `docs/decisions/ADR-74.md`: PEAR vision reasoning runtime. Phase: 2
- `docs/dora-1.0.1-validation.md`: known issues with dora 1.0.1 and the pinned dora CLI build. Phase: 0
- `docs/hardware/so101/`: calibration procedure, execution procedure, and safety-file template for SO-101 real-robot evaluation. Phase: 1, 4
- `examples/nano-household/`: execution-loop example where OctOS acts as the planning node choosing subgoals. Phase: 0
- `src/aisle/nodes/ik_trajectory.py`: staged grasp planner (`StagedPlan`). Phase: 3
- `src/aisle/nodes/budget_guard.py`: safety layer (per-step joint change limits and TCP height floor). Phase: 3
- `src/aisle/nodes/spec_so101.py`, `spec_so101_planner.py`, `graphs/spec_so101_pick.yaml`: SPEC vendor node evaluation in lockstep simulation. Phase: 0
- `graphs/eval_vla_smolvla_so101_lockstep.yaml`: lockstep evaluation graph for SmolVLA on the SO-101 (optional baseline for Phase 5). Phase: 5

## dorobot-studio (workbench)

GitHub: https://github.com/dorobot-org/dorobot-studio

- `README.md`: collection, review, ACT training, Nexus simulation, and replay ("Leader-driven Nexus collection, training and inference"). Phase: 5
- `docs/PLUGINS.md`: build and operating steps for SO-101 Nexus collection, training, and inference. Phase: 5

## OctOS (agent host)

GitHub: https://github.com/octos-org/octos

- `README.md`: model integration and plugin lifecycle. Phase: later
