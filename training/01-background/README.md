# Project background

Architecture overview, comparison with Google's Antigravity Robotics Plugin, skill spec design notes, and P0 scope.

Entry template (copy to the end when adding one):

```
### Title
- Link:
- Local copy: (optional)
- Why read it: one sentence
- Phase: 0 / 1 / 2 / 3 / 4 / 5 / later
```

---

### Article explaining Google's open-source embodied-agent approach (WeChat)
- Link: https://mp.weixin.qq.com/s/nSzgPOt7YPSa0AGk8KP9dg
- Why read it: explains the three roles (model, agent workbench, robot plugin) and two loops (execution loop, development loop) used throughout the comparison docs.
- Key points: the agent writes the task as a control program that calls perception, planning and device APIs; feedback from simulation and the real robot revises the program. High-rate low-level control stays with local controllers; the large model is not called on every cycle.
- Phase: 0

### Google Antigravity Robotics Plugin: official announcement and code
- Link: https://developers.googleblog.com/gemini-hydrogen-for-robotics/ ; code https://github.com/google-deepmind/robotics-antigravity-plugin (Apache 2.0)
- Why read it: the benchmark reference. Focus on `so101-calibration`, `rgb-object-localization`, `motion-planning`, `visual-servoing`, `iteration` and `sim2real-gauntlet` under `skills/`.
- Phase: 0 (browse), 1–3 (read the matching skills closely)

### The Dorobot embodied-agent stack (architecture overview)
- Local copy: [`dorobot-agent-stack.html`](dorobot-agent-stack.html) (open directly in a browser)
- Why read it: architecture overview covering the five roles, the path of one action call, how the two loops share one SPEC skill package, and how Dorobot compares with Google's approach.
- Phase: 0

### Dorobot software stack compared with Google's Antigravity Robotics Plugin
- Local copy: [`dorobot-vs-antigravity.html`](dorobot-vs-antigravity.html) (open directly in a browser)
- Why read it: layer-by-layer capability comparison and P0–P3 roadmap for perception, calibration, certification, and real-robot validation.
- Phase: 0

### Google's skill spec compared with our SPEC skill spec
- Local file: [`skill-spec-comparison.md`](skill-spec-comparison.md)
- Why read it: using `so101-calibration` as the example, compares the structure, execution model and safety mechanisms of procedural agent skills vs. SPEC runtime interfaces, and outlines the calibration porting plan.
- Phase: 0 (overview), 1 (read closely before porting)

### After P0: what the robot will be like
- Local file: [`p0-outcomes.md`](p0-outcomes.md)
- Why read it: explains what the robot can do once P0 is complete, why perception + grasping is distinct from learned intelligence, which limitations remain, and the follow-up directions after P0.
- Phase: 0
