#!/usr/bin/env python3
"""Evaluate an ACT checkpoint in Studio's SO-101 Nexus cube-to-plate scene.

Each trial is one Studio rollout job (``tools/nexus_workflow/worker.py``, kind "rollout",
unchanged) on a copy of the scene with the cube moved to a held-out position. The rollout
starts from the ready pose of the training episodes and runs closed loop for ``--steps``
frames at 20 Hz; Studio scores it with the same rule as the captures (cube lifted at least
25 mm, then settled on the plate). The positions come from the same sampler as
``scripted_demo.py collect`` with the same seed, so

  evaluate.py act --checkpoint CKPT --out DIR --trials 20 --seed 100
  scripted_demo.py collect --out DIR2 --episodes 20 --seed 100

put the cube at the same 20 places for ACT and for the scripted pick_at baseline. Only one
GPU job runs at a time: the trials run one after another.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import subprocess
import sys
import time
from pathlib import Path

import scripted_demo as sd


def trial(job: Path, checkpoint: Path, x: float, y: float, steps: int) -> dict:
    job.mkdir(parents=True, exist_ok=True)
    sd.scene_with_cube(job / "scene.json", x, y)
    cfg = {
        "version": 1,
        "kind": "rollout",
        "output_root": str(job),
        "runtime": str(sd.RUNTIME),
        "model": str(sd.MODEL),
        "scene": str(job / "scene.json"),
        "checkpoint": str(checkpoint),
        "steps": steps,
    }
    (job / "config.json").write_text(json.dumps(cfg))
    with (job / "worker.log").open("w") as log:
        rc = subprocess.run(
            [str(sd.PYTHON), str(sd.WORKFLOW / "worker.py"), str(job / "config.json")],
            cwd=sd.WORKFLOW,
            stdout=log,
            stderr=subprocess.STDOUT,
        ).returncode
    out = {"x": x, "y": y, "worker_exit": rc}
    result = job / "result.json"
    if result.is_file():
        r = json.loads(result.read_text())
        out |= {
            k: r.get(k)
            for k in (
                "task_success",
                "cube_peak_lift_m",
                "cube_settled_on_plate",
                "cube_final_xyz",
                "policy_action_p50_ms",
                "wall_seconds",
            )
        }
    else:
        status = (
            json.loads((job / "status.json").read_text()) if (job / "status.json").is_file() else {}
        )
        out |= {"task_success": False, "error": status.get("message", "no result")}
    return out


def act(checkpoint: Path, out: Path, trials: int, seed: int, steps: int) -> None:
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    rows = []
    for i in range(trials):
        x, y = rng.uniform(*sd.CUBE_X), rng.uniform(*sd.CUBE_Y)  # as in scripted_demo.collect
        t0 = time.monotonic()
        r = trial(out / f"trial{i:03d}", checkpoint, x, y, steps) | {"trial": i}
        r["wall_s"] = round(time.monotonic() - t0, 1)
        rows.append(r)
        print(json.dumps(r), flush=True)
    with (out / "trials.csv").open("w", newline="") as f:
        keys = sorted({k for r in rows for k in r})
        w = csv.DictWriter(f, keys)
        w.writeheader()
        w.writerows(rows)
    ok = sum(1 for r in rows if r.get("task_success"))
    print(f"ACT: {ok}/{len(rows)} successful rollouts ({checkpoint})")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("act")
    a.add_argument("--checkpoint", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--trials", type=int, default=20)
    a.add_argument("--seed", type=int, default=100)
    a.add_argument("--steps", type=int, default=500, help="frames at 20 Hz (25 s)")
    args = p.parse_args(argv)
    act(args.checkpoint.resolve(), args.out, args.trials, args.seed, args.steps)
    return 0


if __name__ == "__main__":
    sys.exit(main())
