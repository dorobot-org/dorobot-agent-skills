#!/usr/bin/env python3
"""Scripted pick-and-place demonstrations in Studio's SO-101 Nexus cube-to-plate scene.

The demonstrator stands in for the physical leader arm: it streams the six joint values a
leader would (body joints in LeRobot calibrated degrees, gripper in percent open) to the
capture runner's ``leader.sock`` at 50 Hz. The trajectory comes from the classical
planner used on the real arm (``so_arm101_node.pick``). The grasp rules differ from the real
arm's where the simulator does: the moving jaw opens along the TCP's -x axis (the URDF's;
the real arm's wrist_roll calibration puts it on -y), the jaws close along the cube's own
faces, the approach is near vertical (80 deg down; see APPROACH_ELEVATION_DEG), and the
fixed jaw (the TCP) comes down half the cube plus 5 mm from its middle. The robot model is
Studio's URDF with the jaw colliders split (``split_jaw_colliders.py``): with one convex
hull per mesh no grasp held.

Each episode is one Studio capture job (``tools/nexus_workflow/worker.py``, unchanged; only
its leader-input function is replaced) on a copy of the scene with the cube moved:
reset, record, play the plan, finish; a take the capture scores as a success is saved
as a LeRobot v3 dataset, any other take is discarded. Every episode starts and ends at
the same ready pose (READY), which is also where ACT rollouts start.

  scripted_demo.py collect --out DIR --episodes 60 [--seed 0]
  scripted_demo.py plan --x 0.21 --y -0.105         (print the plan, nothing runs)
"""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import math
import os
import random
import socket
import subprocess
import sys
import time
from pathlib import Path

GITHUB = Path("/home/demo/Public/github_23garyd")
STUDIO = GITHUB / "dorobot-studio"
WORKFLOW = STUDIO / "tools/nexus_workflow"
NODE_SRC = GITHUB / "so-arm101-dora-node"
PYTHON = GITHUB / "lerobot07-venv/bin/python"
RUNTIME = STUDIO / "runtime/target/release/dorobot-so101-session"
# Studio's URDF with the jaw colliders split (split_jaw_colliders.py): one convex hull per
# mesh made the fixed jaw a wedge that pushed the cube out of the closing jaws.
MODEL = Path(
    os.environ.get(
        "SO101_SIM_MODEL", "/home/demo/Public/so101-nexus-data/model/so101_split_jaws.urdf"
    )
)
SCENE = STUDIO / "data/so101/cube-to-plate.json"

JOINTS = ("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll")
READY = {
    "shoulder_pan": 0.0,
    "shoulder_lift": 0.0,
    "elbow_flex": 0.0,
    "wrist_flex": 0.0,
    "wrist_roll": 0.0,
    "gripper": 40.0,
}
CUBE_M = 0.04  # the scene's cube
PLATE_TOP_M = 0.016  # the scene's plate, resting on the floor
GRASP_Z_M = 0.012  # TCP above the floor at the grasp, low in the cube
# The jaws close along the cube's faces (ALIGN_TO_CUBE), so half the cube and 5 mm clear it.
FIXED_JAW_OFFSET_M = float(os.environ.get("SO101_SIM_JAW_OFFSET", CUBE_M / 2 + 0.005))
GRASP_ALONG_M = float(os.environ.get("SO101_SIM_ALONG", "0"))  # deeper along the approach
# Near vertical: the moving jaw swings about a hinge 75 mm behind its tip, and from -60 deg its
# arc pushed the cube forward along the floor; from -80 deg it presses the cube toward the floor.
# (-90 deg itself does not converge in the solver's elevation check.)
APPROACH_ELEVATION_DEG = float(os.environ.get("SO101_SIM_ELEV", "-80"))
ELEVATION_FALLBACK_DEG = (APPROACH_ELEVATION_DEG, -78.0, -75.0, -72.0, -70.0)
# Close along the cube's own faces (the scene's cube is not rotated) instead of across the
# approach: the jaws then meet a face, not a corner.
ALIGN_TO_CUBE = os.environ.get("SO101_SIM_ALIGN", "1") == "1"
# Of the grasps that plan, the one whose wrist_roll is nearest to this. Choosing the
# smallest turn from READY gave two families 180 deg apart (-79 to -45 and +115 to +139
# deg, the moving jaw on opposite sides), and ACT trained on both averaged them into a
# roll that grasps nothing; with the four faces to choose from one family always plans.
GRASP_ROLL_DEG = float(os.environ.get("SO101_SIM_GRASP_ROLL", "-60"))
RELEASE_PCT = 40.0
# Close only a little past where the jaws meet the 4 cm cube (about 28 % open, from the jaw's
# arc: the real 3 cm cube meets them at 18.9 %): closing to 0 % squeezed the rigid cube out of
# the jaws, or launched it out of the scene, as it overloaded the gripper on the real arm.
CLOSE_PCT = float(os.environ.get("SO101_SIM_CLOSE", "22"))
# Fully open, the moving jaw swings about 90 deg back into a plate 6.5 to 9 cm behind the
# fingertips that sticks out 11 cm on the object's side: a deep grasp ran the cube's top into
# it. Opened to about 55 % it stays tilted forward with a 6 to 8 cm gap at the tips.
OPEN_PCT = float(os.environ.get("SO101_SIM_OPEN", "55"))
PLACE_DROP_M = 0.005
MARGIN_DEG = 5.0
# Which TCP axis the moving jaw opens along: "-y" on the real arm (seen 2026-12-04), but the
# simulator follows the URDF, where the jaw's hinge swings its tip in the TCP's x-z plane.
OPENING_AXIS = os.environ.get("SO101_SIM_OPENING_AXIS", "-x")
# Cube positions sampled for the episodes (the plate stays at the scene's (0.19, 0.105)).
CUBE_X = (0.17, 0.25)
CUBE_Y = (-0.15, -0.04)
# Near the base and the centre line only a grasp from the other roll family plans (3 of
# 100 positions); that corner is left out so every demonstration grasps the same way.
CUBE_EXCLUDED = (0.185, -0.07)  # x below and y above these


def sample_position(rng):
    while True:
        x, y = rng.uniform(*CUBE_X), rng.uniform(*CUBE_Y)
        if not (x < CUBE_EXCLUDED[0] and y > CUBE_EXCLUDED[1]):
            return x, y


SEND_HZ = 50
# No hold at the start, and the leader starts as the recording does: a policy that sees the
# same ready pose and the same image for the first second of every episode learns to stay
# there (ACT, one action step at a time, never left READY).
HOLD_START_S, HOLD_CLOSE_S, HOLD_RELEASE_S, HOLD_END_S = 0.0, 0.8, 0.6, 1.5
FPS = 20


def _pick_module():
    sys.path.insert(0, str(NODE_SRC))
    import so_arm101_node.pick as pick

    return pick


def _bounds_deg():
    """Joint ranges (deg) from the URDF the runtime loads, less the planner margin."""
    import xml.etree.ElementTree as ET

    pick = _pick_module()
    root = ET.parse(MODEL).getroot()
    raw = {}
    for j in JOINTS:
        lim = root.find(f"./joint[@name='{j}']/limit")
        raw[j] = (
            math.degrees(float(lim.attrib["lower"])),
            math.degrees(float(lim.attrib["upper"])),
        )
    raw["gripper"] = (0.0, 100.0)
    return pick.usable_bounds(raw, MARGIN_DEG)


def _jaw_directions(cx, cy):
    """Where the moving jaw may open: along the cube's faces (the four world axes), or
    square to the approach on either side."""
    if ALIGN_TO_CUBE:
        return [(1.0, 0.0), (0.0, 1.0), (-1.0, 0.0), (0.0, -1.0)]
    yaw = math.atan2(cy, cx)
    return [(-side * math.sin(yaw), side * math.cos(yaw)) for side in (1, -1)]


def _grasp(pick, cx, cy, jaw_dir, elevation_deg):
    e, yaw = math.radians(elevation_deg), math.atan2(cy, cx)
    a = (math.cos(e) * math.cos(yaw), math.cos(e) * math.sin(yaw), math.sin(e))
    ox, oy = jaw_dir  # where the moving jaw opens
    if OPENING_AXIS == "-y":
        x_axis = (-a[2] * oy, a[2] * ox, a[0] * oy - a[1] * ox)  # a x (ox, oy, 0)
    else:
        sign = 1.0 if OPENING_AXIS == "+x" else -1.0
        x_axis = (sign * ox, sign * oy, 0.0)
    tcp = (
        cx - FIXED_JAW_OFFSET_M * ox + GRASP_ALONG_M * math.cos(yaw),
        cy - FIXED_JAW_OFFSET_M * oy + GRASP_ALONG_M * math.sin(yaw),
        GRASP_Z_M,
    )
    return pick.Grasp(tcp, approach=a, jaw=x_axis, free_yaw=True), tcp


def plan(cube_xy, plate_xy):
    """Waypoints (stage, joints incl. gripper %, speed) from READY back to READY.

    Each jaw direction is tried from the steepest approach down: near vertical the
    solver's elevation check (0.2 deg, on the asin of the approach's z) sometimes does not
    converge, and a slightly less steep approach then plans.
    """
    pick = _pick_module()
    bounds = _bounds_deg()
    pick_profile = pick.Profile(
        approach_m=0.05,
        staging_z=None,
        transfer_z=0.07,
        lift_m=0.04,
        open_pct=OPEN_PCT,
        pregrasp_pct=OPEN_PCT,
        grasp_pct=CLOSE_PCT,
    )
    options, errors = [], []
    for jaw_dir in _jaw_directions(*cube_xy):
        for elevation in ELEVATION_FALLBACK_DEG:
            grasp, _ = _grasp(pick, *cube_xy, jaw_dir, elevation)
            try:
                wps = pick.plan_pick(grasp, READY, bounds, pick_profile)
            except pick.PlanError as e:
                errors.append(str(e))
                continue
            options.append((abs(wps[-1].joints["wrist_roll"] - GRASP_ROLL_DEG), grasp, wps))
            break
    if not options:
        raise pick.PlanError(errors[0])
    _, grasp, picked = min(options, key=lambda o: o[0])
    target = (plate_xy[0], plate_xy[1], GRASP_Z_M + PLATE_TOP_M + PLACE_DROP_M)
    place_profile = pick.Profile(
        approach_m=0.05,
        staging_z=None,
        transfer_z=max(0.07, target[2] + 0.03),
        lift_m=0.04,
        open_pct=RELEASE_PCT,
        pregrasp_pct=100.0,
        grasp_pct=CLOSE_PCT,
    )
    start = picked[-1].joints

    def place(tcp):
        return pick.plan_place(tcp, start, grasp, bounds, place_profile, dict(READY))

    at = next(w for w in place(target) if w.stage == "release")
    t = pick.tcp_transform(at.joints)
    col, sign = (1, -1.0) if OPENING_AXIS == "-y" else (0, 1.0 if OPENING_AXIS == "+x" else -1.0)
    ox, oy = sign * t[0][col], sign * t[1][col]
    h = math.hypot(ox, oy)
    tcp = (target[0] - CUBE_M / 2 * ox / h, target[1] - CUBE_M / 2 * oy / h, target[2])
    return [*picked, *place(tcp)]


def timed(waypoints):
    """[(t, [5 joints deg, gripper %])]: straight lines in joint space at each stage's
    speed, holds after the close and the release, READY at both ends."""
    names = (*JOINTS, "gripper")
    out = [(0.0, [READY[n] for n in names])]
    t = HOLD_START_S
    if t > 0:
        out.append((t, [READY[n] for n in names]))
    prev = READY
    for w in waypoints:
        body = max(abs(w.joints[j] - prev[j]) for j in JOINTS)
        grip = abs(w.joints["gripper"] - prev["gripper"])
        t += max(body / max(w.speed_deg_s, 1e-6), grip / 80.0, 0.25)
        out.append((t, [w.joints[n] for n in names]))
        if w.stage in ("close", "release"):
            t += HOLD_CLOSE_S if w.stage == "close" else HOLD_RELEASE_S
            out.append((t, [w.joints[n] for n in names]))
        prev = w.joints
    out.append((t + HOLD_END_S, out[-1][1]))
    return out


def sample(timeline, t):
    if t <= timeline[0][0]:
        return timeline[0][1]
    for (t0, a), (t1, b) in itertools.pairwise(timeline):
        if t <= t1:
            f = 0.0 if t1 <= t0 else (t - t0) / (t1 - t0)
            f = 0.5 - 0.5 * math.cos(math.pi * f)  # eased, as the node moves
            return [x + (y - x) * f for x, y in zip(a, b)]
    return timeline[-1][1]


# -- the worker side: runs inside Studio's worker process (``scripted_demo.py worker CFG``) --


def _recording(status):
    try:
        return json.loads(status.read_text()).get("phase") == "recording"
    except (OSError, ValueError):
        return False


def scripted_leader(config, directory, stop, errors):
    """Replacement for capture.leader_input: READY until the take is recording, then the
    plan."""
    fd = None
    try:
        timeline = json.loads((Path(directory) / "plan.json").read_text())
        status = Path(directory) / "status.json"
        fd = os.open(directory, os.O_DIRECTORY)
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as channel:
            channel.setblocking(False)
            channel.connect(f"/proc/self/fd/{fd}/leader.sock")
            started = None
            deadline = time.monotonic()
            while not stop.is_set():
                if started is None and _recording(status):
                    started = time.monotonic()
                t = 0.0 if started is None else time.monotonic() - started
                try:
                    channel.send(json.dumps(sample(timeline, t)).encode())
                except BlockingIOError:
                    pass
                deadline = max(deadline + 1 / SEND_HZ, time.monotonic())
                stop.wait(deadline - time.monotonic())
    except Exception as error:
        if not stop.is_set():
            errors.put(error)
    finally:
        if fd is not None:
            os.close(fd)


def run_worker(config_path):
    sys.path.insert(0, str(WORKFLOW))
    os.chdir(WORKFLOW)
    import capture
    import worker

    capture.leader_input = scripted_leader
    original = capture.Capture

    def labelled(protocol, output, source_mode):
        return original(protocol, output, source_mode="scripted_pick_at")

    capture.Capture = labelled
    return worker.main(config_path)


# -- the driver --------------------------------------------------------------------------


def scene_with_cube(path, x, y):
    scene = json.loads(SCENE.read_text())
    cube = next(o for o in scene if o["name"] == "cube_6")
    cube["position"] = [round(x, 4), round(y, 4), cube["position"][2]]
    path.write_text(json.dumps(scene, indent=1))
    plate = next(o for o in scene if o["name"] == "plate")
    return plate["position"][:2]


def episode(job, x, y, log):
    job.mkdir(parents=True, exist_ok=True)
    plate_xy = scene_with_cube(job / "scene.json", x, y)
    timeline = timed(plan((x, y), plate_xy))
    (job / "plan.json").write_text(json.dumps(timeline))
    cfg = {
        "version": 1,
        "kind": "capture",
        "output_root": str(job),
        "synthetic": True,
        "runtime": str(RUNTIME),
        "model": str(MODEL),
        "scene": str(job / "scene.json"),
    }
    (job / "config.json").write_text(json.dumps(cfg))
    w = subprocess.Popen(
        [str(PYTHON), str(Path(__file__).resolve()), "worker", str(job / "config.json")],
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    cid = 0

    def status():
        try:
            return json.loads((job / "status.json").read_text())
        except (OSError, ValueError):
            return {}

    def send(action):
        nonlocal cid
        cid += 1
        (job / "command.json").write_text(json.dumps({"version": 1, "id": cid, "action": action}))

    def wait(pred, what, timeout=90.0):
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            s = status()
            if w.poll() is not None:
                raise RuntimeError(
                    f"worker exited {w.returncode} waiting for {what}: {s.get('message')}"
                )
            if pred(s):
                return s
            time.sleep(0.1)
        raise RuntimeError(f"timeout waiting for {what}: {s.get('phase')} {s.get('message')}")

    result = {"x": x, "y": y, "plan_s": round(timeline[-1][0], 2)}
    try:
        wait(lambda s: s.get("phase") == "reset_required", "start", 120)
        send("reset")
        wait(lambda s: s.get("phase") == "ready", "reset")
        send("record")
        wait(lambda s: s.get("phase") == "recording", "recording")
        frames = math.ceil(timeline[-1][0] * FPS) + 4
        wait(lambda s: s.get("frames", 0) >= frames, "the plan", timeline[-1][0] * 3 + 30)
        send("finish")
        s = wait(lambda s: s.get("phase") == "review", "review")
        result["success"] = bool(s.get("task_success"))
        pending = next(job.glob(".episode-*.pending"), None)
        if pending is not None:  # keep the score and trace of every take, saved or not
            for name in ("result.json", "trace.json"):
                if (pending / name).is_file():
                    (job / f"take-{name}").write_bytes((pending / name).read_bytes())
        if result["success"]:
            send("save")
            s = wait(lambda s: s.get("phase") == "saved", "saved", 240)
            result["dataset"] = s.get("dataset")
        else:
            send("discard")
            wait(lambda s: s.get("phase") == "reset_required", "discard")
        take = (
            json.loads((job / "take-result.json").read_text())
            if (job / "take-result.json").is_file()
            else {}
        )
        result |= {
            k: take.get(k) for k in ("cube_peak_lift_m", "cube_settled_on_plate", "cube_final_xyz")
        }
    finally:
        send("stop")
        try:
            w.wait(30)
        except subprocess.TimeoutExpired:
            w.kill()
    return result


def collect(out, episodes, seed):
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    rows = []
    with (out / "collect.log").open("a") as log:
        for i in range(episodes):
            x, y = sample_position(rng)
            job = out / f"ep{i:03d}"
            t0 = time.monotonic()
            try:
                r = episode(job, x, y, log)
            except Exception as e:  # noqa: BLE001  (one failed episode does not stop the run)
                r = {"x": x, "y": y, "success": False, "error": str(e)}
            r |= {"episode": i, "wall_s": round(time.monotonic() - t0, 1)}
            rows.append(r)
            print(json.dumps(r), flush=True)
    with (out / "episodes.csv").open("w", newline="") as f:
        keys = sorted({k for r in rows for k in r})
        csv.DictWriter(f, keys).writeheader()
        csv.DictWriter(f, keys).writerows(rows)
    ok = sum(1 for r in rows if r.get("success"))
    print(f"{ok}/{len(rows)} successful demonstrations saved under {out}")


def main(argv=None):
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--out", type=Path, required=True)
    c.add_argument("--episodes", type=int, default=60)
    c.add_argument("--seed", type=int, default=0)
    pl = sub.add_parser("plan")
    pl.add_argument("--x", type=float, required=True)
    pl.add_argument("--y", type=float, required=True)
    wk = sub.add_parser("worker")
    wk.add_argument("config")
    a = p.parse_args(argv)
    if a.cmd == "worker":
        return run_worker(a.config)
    if a.cmd == "plan":
        wps = plan((a.x, a.y), (0.19, 0.105))
        for w in wps:
            print(w.stage, {k: round(v, 1) for k, v in w.joints.items()}, w.speed_deg_s)
        print("duration", round(timed(wps)[-1][0], 1), "s")
        return 0
    collect(a.out, a.episodes, a.seed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
