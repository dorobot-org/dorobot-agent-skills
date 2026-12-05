# Dorobot Agent Skills — SO-101 Embodied Agent Docs & Notes

Documentation, architecture analysis, calibration artifacts, dataflow traces, reference material, and engineering progress notes for the Dorobot SO-101 embodied-agent grasping stack (camera calibration, visual localization, damped least-squares IK, MCP skill integration, and supervised real-robot pick-and-place).

## Contents

| Path | What it holds |
|---|---|
| [`docs/dataflow.md`](docs/dataflow.md) | End-to-end dataflow trace from an MCP tool call to the SO-101 servos (runtime path and AISLE lockstep evaluation path, with numbered safety checks S1–S20) |
| [`docs/calibration/`](docs/calibration/) | Printable OpenCV checkerboard generator (`make_checkerboard.py`), A4/Letter PDFs, and camera intrinsic calibration JSON files |
| [`notes/so101-progress.md`](notes/so101-progress.md) | Engineering log covering Phases 0–4: simulation baseline, camera & hand-eye calibration, VLM vs. colour localization, IK & `pick_at`, and real-robot pick-and-place validation |
| [`training/README.md`](training/README.md) | Phase-ordered reading list and index of background material |
| [`training/01-background/`](training/01-background/) | Architecture overview, capability comparison against Google's Antigravity Robotics Plugin, skill spec comparison, and P0 outcome analysis |
| [`training/02-papers/`](training/02-papers/) | Curated paper reading list (downloaded PDFs stay local in `pdf/` via `.gitignore`) |
| [`training/03-websites/`](training/03-websites/) | Official documentation, tutorials, and open-source project links |
| [`training/04-repos/`](training/04-repos/) | Index of related Dorobot / dora-rs / AISLE / OctOS repositories and key source files |

## Adding reference material

1. Place new material in the matching folder under `training/` (`01-background`, `02-papers`, `03-websites`, or `04-repos`).
2. Append an entry to that folder's `README.md` using the template at the top of the file.
3. If it belongs on the phase-ordered reading path, add a line under the matching phase in [`training/README.md`](training/README.md).
4. Keep downloaded paper PDFs local in `training/02-papers/pdf/` (excluded by `.gitignore`) and preserve the upstream arXiv/DOI link in the list.

## License

Licensed under the [Apache License 2.0](LICENSE).
