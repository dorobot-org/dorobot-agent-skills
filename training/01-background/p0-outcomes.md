# After P0: what the robot will be like

The robot becomes **more useful**, not better at thinking. Decisions are still made by the large-model agent; what P0 adds is "eyes" and "hands", so that for the first time the agent's decisions can act on an object anywhere on a real table.

## Before and after

| | Now | After P0 |
|---|---|---|
| **See** | Blind. In simulation, object positions are read from ground truth; on the real robot there is no perception | Cameras are calibrated; a vision model finds the object in the overhead view and computes its position in the arm's frame |
| **Move** | Only to named poses or given joint angles | With IK and `pick_at(x, y)`, it can grasp an object at any reachable spot on the table |
| **Use** | A person has to supply exact numbers | Say "put the red cube on the plate" in Claude Code and the agent calls localization, `pick_at` and `place_at` in turn |
| **Verify** | 10/10 in simulation only | 10/10 in simulation, at least 4 of 5 on the real robot, on video |

## Why this is not "smarter"

Look at the system as three layers:

- **Brain**: understands instructions, breaks down tasks, chooses tools. This layer is the large model, and P0 **does not change** it.
- **Eyes**: new perception capability; the biggest change in P0.
- **Hands**: new IK and grasping actions.

So the robot can do more, but it has not learned anything new and does not learn from experience. Limitations that remain after P0:

- It only grasps from above; the table must be flat and objects simple (cubes, medicine boxes).
- On failure it can at most retry; it cannot work out what went wrong and try another way.
- No force control, so it is unsuitable for fragile or complex-shaped objects.
- If the scene changes (for example the camera moves), it needs recalibration.

## Practical benefits for the project

1. **Closes the P0 item against Google**: the core demo of Google's Antigravity plugin is "agent + camera makes the arm pick something up". Once done, we have equivalent capability on this item, backed by real-robot video and a reproducible simulation evaluation.
2. **Reusable capabilities**: calibration, localization and `pick_at` are all offered through the unified SPEC tool interface. Other arms (the Nano dual-arm, LeKiwi) can use these skills directly once they implement the same vendor node.
3. **End-to-end evaluation path**: the same code is validated in AISLE's lockstep simulation first, then on the real robot. Future planner changes or vision-model swaps can be compared in simulation first.
4. **Decisions backed by data**: which vision model to use comes from the phase 2 comparison table; classical planning vs imitation learning comes from the phase 5 report.
5. **Reusable bring-up workflow**: establishes a repeatable calibration, localization, and validation template for bringing up additional arms.

## What actually makes it smarter comes later

- **Phase 5 imitation learning (ACT)**: the robot learns motions from demonstrations instead of hand-written rules. This is the first step toward "learning"; the comparison report will tell us whether to keep investing.
- **Visual servoing (P2 fine alignment)**: correct the motion while watching, instead of looking once and grasping blind.
- **Failure detection and recovery**: combine servo load readings (added in phase 1) with the camera image to judge whether the grasp held or the object fell, then decide the next step.
- **Stronger end-to-end models**: for example vision-language-action models like SmolVLA; AISLE already has an evaluation graph for it (`graphs/eval_vla_smolvla_so101_lockstep.yaml`) that can serve as a future baseline.

**In one sentence**: P0 takes the robot from "can move" to "can do work": it can see and grasp. Getting smarter depends on the learning and closed-loop capabilities after phase 5.
