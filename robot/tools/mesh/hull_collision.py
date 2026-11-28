"""SO-ARM101 visual 메쉬 -> 단순화한 볼록 껍질(convex hull) 충돌 메쉬.

robot_description/meshes/visual/so101/<이름>.stl -> meshes/collision/so101/<이름>_hull.stl
면 수가 --max-faces 를 넘으면 정점을 격자로 양자화해 줄인다 (오차 <= 격자/2).
그리퍼 턱 2개는 jaw_decompose.py 로 볼록 조각 여러 개를 만든다.
원본 STL을 그대로 충돌 형상으로 쓰면 Gazebo가 과열되어 만든 것이다.

사용: python3 hull_collision.py [--max-faces 200] [--out <폴더>]
     --out 을 임시 폴더로 주면 저장소 메쉬를 덮어쓰지 않고 결과만 확인할 수 있다.
"""

import argparse
import re
import struct
from pathlib import Path

import numpy as np
from scipy.spatial import ConvexHull

MESHES = Path(__file__).resolve().parents[2] / "src/robot_description/meshes"
VISUAL_DIR = MESHES / "visual/so101"
COLLISION_DIR = MESHES / "collision/so101"
JAWS = ["wrist_roll_follower_so101_v1", "moving_jaw_so101_v1"]
MAX_FACES = 200
GRIDS = [0, 0.0005, 0.001, 0.0015, 0.002, 0.003, 0.004, 0.006]


def load_stl(path):
    data = open(path, "rb").read()
    n = struct.unpack("<I", data[80:84])[0] if len(data) >= 84 else 0
    if 84 + 50 * n == len(data):
        tri = np.frombuffer(
            data, dtype=np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]), count=n, offset=84
        )
        pts = tri["v"].reshape(-1, 3).astype(np.float64)
    else:
        pts = np.array(
            [
                [float(x) for x in m.groups()]
                for m in re.finditer(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", data)
            ]
        )
    return np.unique(pts, axis=0)


def simplified_hull(pts):
    for g in GRIDS:
        p = pts if g == 0 else np.unique(np.round(pts / g) * g, axis=0)
        hull = ConvexHull(p)
        if len(hull.simplices) <= MAX_FACES:
            return p, hull, g
    return p, hull, g


def write_stl(path, p, hull):
    c = p[hull.vertices].mean(axis=0)
    with open(path, "wb") as f:
        f.write(b"convex hull collision".ljust(80, b"\0"))
        f.write(struct.pack("<I", len(hull.simplices)))
        for s in hull.simplices:
            a, b, d = p[s]
            nrm = np.cross(b - a, d - a)
            if np.dot(nrm, a - c) < 0:  # 바깥쪽을 향하도록 정렬
                b, d = d, b
                nrm = -nrm
            nrm = nrm / (np.linalg.norm(nrm) or 1)
            f.write(struct.pack("<12fH", *nrm, *a, *b, *d, 0))


def main():
    global MAX_FACES
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--max-faces", type=int, default=MAX_FACES)
    parser.add_argument("--out", type=Path, default=COLLISION_DIR)
    args = parser.parse_args()
    MAX_FACES = args.max_faces
    args.out.mkdir(parents=True, exist_ok=True)

    for src in sorted(VISUAL_DIR.glob("*.stl")):
        if src.stem in JAWS:
            continue
        pts = load_stl(src)
        p, hull, g = simplified_hull(pts)
        write_stl(args.out / f"{src.stem}_hull.stl", p, hull)
        print(
            f"  {src.name:40s} {len(pts):6d} verts -> {len(hull.simplices):4d} faces"
            f" (grid {g * 1000:.1f} mm)"
        )
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
