#!/usr/bin/env python3
"""Train ACT on saved Nexus episodes with Studio's train job, and record what it cost.

Runs ``tools/nexus_workflow/worker.py`` with a "train" config (Studio's ACT settings: chunk
20, one action step, batch up to 8, no pretrained backbone) on every LeRobot v3 dataset
under ``--dataset``, and samples the GPU's memory use every 2 s while it runs. Writes
``train-summary.json`` next to Studio's outputs: steps, wall time, peak GPU memory, the
number of episodes and frames, and the checkpoint path.

  train_act.py --dataset DIR --out DIR --steps 20000
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import scripted_demo as sd


def gpu_used_mib() -> int | None:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout
        return int(out.split()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--dataset", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--steps", type=int, default=20000)
    a = p.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    cfg = {
        "version": 1,
        "kind": "train",
        "output_root": str(a.out.resolve()),
        "dataset": str(a.dataset.resolve()),
        "steps": a.steps,
    }
    (a.out / "config.json").write_text(json.dumps(cfg))
    baseline = gpu_used_mib()
    peak = [baseline or 0]
    done = threading.Event()

    def sample():
        while not done.wait(2.0):
            used = gpu_used_mib()
            if used is not None:
                peak[0] = max(peak[0], used)

    threading.Thread(target=sample, daemon=True).start()
    t0 = time.monotonic()
    with (a.out / "worker.log").open("w") as log:
        rc = subprocess.run(
            [str(sd.PYTHON), str(sd.WORKFLOW / "worker.py"), str(a.out / "config.json")],
            cwd=sd.WORKFLOW,
            stdout=log,
            stderr=subprocess.STDOUT,
        ).returncode
    done.set()
    status = json.loads((a.out / "status.json").read_text())
    sources = a.out / "dataset-sources.json"
    prov = json.loads(sources.read_text()) if sources.is_file() else {}
    summary = {
        "exit": rc,
        "phase": status.get("phase"),
        "message": status.get("message"),
        "steps": a.steps,
        "wall_s": round(time.monotonic() - t0, 1),
        "gpu_mem_before_mib": baseline,
        "gpu_mem_peak_mib": peak[0],
        "episodes": prov.get("total_episodes"),
        "frames": prov.get("total_frames"),
        "checkpoint": status.get("checkpoint"),
    }
    (a.out / "train-summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    return rc


if __name__ == "__main__":
    sys.exit(main())
