"""Write a copy of the SO-101 URDF whose jaw colliders keep the gap between the jaws.

Studio's Nexus session loads every URDF collision mesh as one convex hull. The fixed jaw
is part of the wrist_roll_follower mesh, so its hull spans from the jaw to the wrist body
and fills the space between the jaws in a wedge (its inner face slopes about 0.4 m/m from
the tip, instead of the real flat face at TCP x = 0); a closing gripper pushes a cube out
past the fingertips. Here the fixed jaw and the wrist body become separate collision
meshes, and the moving jaw is cut into slabs along its length, so that each convex hull
stays close to the real shape. The visual meshes are unchanged.

Usage: split_jaw_colliders.py SRC_URDF OUT_DIR   (writes OUT_DIR/so101_split_jaws.urdf)
"""

from __future__ import annotations

import os
import re
import struct
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import ConvexHull

FINGER_X_MIN = -0.0005  # TCP frame: the fixed jaw lies at x >= 0
FINGER_Z_MIN = -0.0605  # TCP frame: deeper is the wrist body
MOVING_SLABS = 3


def read_stl(path: Path) -> np.ndarray:
    b = path.read_bytes()
    n = struct.unpack("<I", b[80:84])[0]
    dt = np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")])
    return np.frombuffer(b[84 : 84 + n * 50], dtype=dt)["v"].reshape(-1, 3).astype(float)


def write_hull(points: np.ndarray, path: Path) -> None:
    hull = ConvexHull(points)
    centre = points[hull.vertices].mean(axis=0)
    out = bytearray(80) + struct.pack("<I", len(hull.simplices))
    for tri in hull.simplices:
        v = points[tri]
        n = np.cross(v[1] - v[0], v[2] - v[0])
        if np.dot(n, v[0] - centre) < 0:  # outward
            v = v[[0, 2, 1]]
            n = -n
        n = n / (np.linalg.norm(n) or 1.0)
        out += struct.pack("<12fH", *n, *v.ravel(), 0)
    path.write_bytes(bytes(out))


def rpy(r: float, p: float, y: float) -> np.ndarray:
    cr, sr, cp, sp, cy, sy = np.cos(r), np.sin(r), np.cos(p), np.sin(p), np.cos(y), np.sin(y)
    return np.array(
        [
            [cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
            [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
            [-sp, cp * sr, cp * cr],
        ]
    )


def pose(xyz, r) -> np.ndarray:
    m = np.eye(4)
    m[:3, :3] = rpy(*r)
    m[:3, 3] = xyz
    return m


def apply(m: np.ndarray, p: np.ndarray) -> np.ndarray:
    return (m @ np.c_[p, np.ones(len(p))].T).T[:, :3]


def collision_xml(files: list[str]) -> str:
    return "".join(
        f'\n    <collision>\n      <origin xyz="0 0 0" rpy="0 0 0"/>\n      <geometry>\n'
        f'        <mesh filename="{f}"/>\n      </geometry>\n    </collision>'
        for f in files
    )


def main(src: Path, out: Path) -> None:
    assets = src.parent / "assets"
    (out / "collision").mkdir(parents=True, exist_ok=True)
    link = out / "assets"
    if not link.exists():
        os.symlink(assets.resolve(), link)
    # The fixed jaw: the wrist_roll_follower mesh, in the gripper_link frame.
    follower = pose((0, -0.000218214, 0.000949706), (-3.14159, 0, 0))
    to_tcp = np.linalg.inv(pose((-0.0079, -0.000218121, -0.0981274), (0, 3.14159, 0)))
    pts = apply(follower, read_stl(assets / "wrist_roll_follower_so101_v1.stl"))
    tcp = apply(to_tcp, pts)
    finger = (tcp[:, 0] >= FINGER_X_MIN) & (tcp[:, 2] >= FINGER_Z_MIN)
    write_hull(pts[finger], out / "collision/fixed_jaw.stl")
    write_hull(pts[~finger], out / "collision/wrist_body.stl")
    # The moving jaw, in its link frame, cut across its longest axis.
    pts = apply(pose((0, 0, 0.0189), (0, 0, 0)), read_stl(assets / "moving_jaw_so101_v1.stl"))
    axis = np.linalg.svd(pts - pts.mean(axis=0), full_matrices=False)[2][0]
    t = (pts - pts.mean(axis=0)) @ axis
    edges = np.linspace(t.min(), t.max(), MOVING_SLABS + 1)
    moving = []
    for i in range(MOVING_SLABS):
        overlap = 0.001  # the slabs overlap so no seam opens between them
        sel = (t >= edges[i] - overlap) & (t <= edges[i + 1] + overlap)
        name = f"collision/moving_jaw_{i}.stl"
        write_hull(pts[sel], out / name)
        moving.append(name)
    urdf = src.read_text()
    follower_col = re.compile(
        r"\n    <collision>\s*<origin[^>]*/>\s*<geometry>\s*"
        r'<mesh filename="assets/wrist_roll_follower_so101_v1.stl"/>\s*</geometry>\s*</collision>'
    )
    jaw_col = re.compile(
        r"\n    <collision>\s*<origin[^>]*/>\s*<geometry>\s*"
        r'<mesh filename="assets/moving_jaw_so101_v1.stl"/>\s*</geometry>\s*</collision>'
    )
    urdf, n1 = follower_col.subn(
        collision_xml(["collision/fixed_jaw.stl", "collision/wrist_body.stl"]), urdf
    )
    urdf, n2 = jaw_col.subn(collision_xml(moving), urdf)
    if (n1, n2) != (1, 1):
        sys.exit(f"expected one collision each, replaced {n1} and {n2}")
    (out / "so101_split_jaws.urdf").write_text(urdf)
    print(out / "so101_split_jaws.urdf")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
