# Websites and official docs

Entry template (copy to the end of the matching section when adding one):

```
- **Name**: link
  Why read it: one sentence. Phase: 0–5 / later.
```

---

## Runtime and simulation

- **dora-rs website and docs**: https://dora-rs.ai ; code https://github.com/dora-rs/dora
  Why read it: every node runs on a dora dataflow. Start with dataflow YAML, the Python node API, and the difference between `dora run` and `dora up`. Note that this project uses dora 1.0.1, and AISLE uses a pinned dora CLI build (see [`04-repos`](../04-repos/README.md)). Phase: 0.
- **Apache Arrow (Python)**: https://arrow.apache.org/docs/python/
  Why read it: dora nodes pass Arrow arrays to each other; reading and writing `pa.array` is an everyday task. Phase: 0.
- **Genesis**: https://genesis-world.readthedocs.io ; code https://github.com/Genesis-Embodied-AI/Genesis
  Why read it: AISLE's default physics engine for CUDA simulation evaluations. Phase: 3.
- **MuJoCo**: https://mujoco.readthedocs.io
  Why read it: the skills repo's simulation backend and Google's plugin both use MuJoCo. Phase: 3.

## Robot hardware

- **LeRobot SO-101 docs**: https://huggingface.co/docs/lerobot/so101 ; code https://github.com/huggingface/lerobot
  Why read it: SO-101 assembly, servo ID setup, calibration procedure and calibration file format. Our node keeps LeRobot's calibration format. Phase: 0, 1, 5.
- **SO-ARM100/101 hardware repo**: https://github.com/TheRobotStudio/SO-ARM100
  Why read it: mechanical design, bill of materials and 3D-print files. Phase: later.
- **LeKiwi**: https://github.com/SIGRobotics-UIUC/LeKiwi
  Why read it: a mobile platform made of an SO-101 arm plus a three-wheel omni base sharing one servo bus. The Nano dual-arm platform is wired the same way. Phase: later.

## Agents and tool calling

- **Model Context Protocol**: https://modelcontextprotocol.io
  Why read it: the bridge exposes robot actions as tools over MCP, and Claude Code, OctOS and other clients call them the same way. Understand `tools/list` and `tools/call` first. Phase: 0.
- **Claude Code docs**: https://docs.claude.com/en/docs/claude-code/overview
  Why read it: day-to-day development and MCP client testing. Focus on permission modes, `CLAUDE.md` and MCP server configuration. Phase: 0.
- **Antigravity workbench features**: https://antigravity.google/docs/features
  Why read it: what the agent host can do in Google's approach, to compare with Claude Code. Phase: 0 (optional).

## Vision and calibration

- **OpenCV camera calibration tutorial**: https://docs.opencv.org/4.x/dc/dbb/tutorial_py_calibration.html
  Why read it: a complete example of solving for intrinsics and distortion coefficients with a checkerboard. Phase: 1.
- **OpenCV calib3d module (including `calibrateHandEye`)**: https://docs.opencv.org/4.x/d9/d0c/group__calib3d.html
  Why read it: parameters and available solvers of the hand-eye calibration function. Phase: 1.
