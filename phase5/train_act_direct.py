#!/usr/bin/env python3
"""Train ACT with Studio's settings but an ImageNet-pretrained vision backbone.

Studio's train job (``train_act.py``) always passes
``--policy.pretrained_backbone_weights=null``: the ResNet18 starts from random weights,
and 55 episodes (about 15k frames) were not enough for it to place the gripper on the
cube. This runs ``lerobot.scripts.lerobot_train`` directly on the dataset a Studio train
job already prepared (``<studio job>/training-dataset``), with the same arguments except
the backbone weights (LeRobot's default ``ResNet18_Weights.IMAGENET1K_V1``) and the step
count, and copies the job's ``nexus_provenance.json`` into the checkpoint so Studio's
rollout starts from the same ready pose. ``evaluate.py`` then runs it unchanged.

  train_act_direct.py --studio-job DIR --out DIR --steps 40000
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import scripted_demo as sd
from train_act import gpu_used_mib

REPO_ID = "local/so101_nexus_cube_to_plate"  # tools/nexus_workflow/artifacts.py


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--studio-job", type=Path, required=True, help="a finished train_act.py --out")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--steps", type=int, default=40000)
    a = p.parse_args(argv)
    job = a.studio_job.resolve()
    dataset = job / "training-dataset"
    sources = json.loads((job / "dataset-sources.json").read_text())
    a.out.mkdir(parents=True, exist_ok=True)
    run = a.out.resolve() / "training"
    args = [
        str(sd.PYTHON), "-u", "-m", "lerobot.scripts.lerobot_train",
        f"--dataset.repo_id={REPO_ID}", f"--dataset.root={dataset}",
        "--dataset.video_backend=pyav", "--policy.type=act", "--policy.push_to_hub=false",
        "--policy.pretrained_backbone_weights=ResNet18_Weights.IMAGENET1K_V1",
        "--policy.chunk_size=20", "--policy.n_action_steps=1",
        f"--output_dir={run}", f"--steps={a.steps}", f"--save_freq={a.steps}",
        f"--log_freq={max(1, min(50, a.steps // 20))}",
        f"--batch_size={min(8, sources['total_frames'])}", "--num_workers=0",
    ]  # fmt: skip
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
    with (a.out / "training.log").open("w") as log:
        rc = subprocess.run(args, stdout=log, stderr=subprocess.STDOUT).returncode
    done.set()
    checkpoint = run / "checkpoints" / f"{a.steps:06d}" / "pretrained_model"
    if rc == 0:
        shutil.copy(next(job.glob("training/checkpoints/*/pretrained_model/nexus_provenance.json")),
                    checkpoint / "nexus_provenance.json")  # fmt: skip
    summary = {
        "exit": rc, "steps": a.steps, "wall_s": round(time.monotonic() - t0, 1),
        "gpu_mem_before_mib": baseline, "gpu_mem_peak_mib": peak[0],
        "episodes": sources.get("total_episodes"), "frames": sources.get("total_frames"),
        "backbone": "ResNet18_Weights.IMAGENET1K_V1", "checkpoint": str(checkpoint),
    }  # fmt: skip
    (a.out / "train-summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    return rc


if __name__ == "__main__":
    sys.exit(main())
