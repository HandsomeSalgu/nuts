"""그리퍼 턱 2개를 볼록 조각(CoACD)으로 분해해 충돌 메쉬를 만들고, 원본 대비 형상 오차를 출력한다.

robot_description/meshes/visual/so101/<턱>.stl -> meshes/collision/so101/<턱>_partNN.stl
나머지 링크는 hull_collision.py 의 볼록 껍질 하나를 쓴다. 집기 검증 결과는 #107 덧글.

사용 (coacd·trimesh 필요, 집 시뮬레이터 PC는 ~/coacd_venv):
  ~/coacd_venv/bin/python jaw_decompose.py [--threshold 0.03] [--max-pieces 12]
                                           [--faces-per-piece 64] [--out <폴더>]
"""

import argparse
from pathlib import Path

import coacd
import hull_collision as hc
import numpy as np
import trimesh
from geom_compare import load_tris, sample_surface
from scipy.spatial import ConvexHull, cKDTree


def decompose(name, out_dir, threshold, max_pieces):
    src = hc.VISUAL_DIR / f"{name}.stl"
    m = trimesh.load(src, force="mesh")
    parts = coacd.run_coacd(
        coacd.Mesh(m.vertices, m.faces),
        threshold=threshold,
        max_convex_hull=max_pieces,
        preprocess_mode="auto",
    )
    hulls = []
    for i, (v, _) in enumerate(parts):
        p, hull, _g = hc.simplified_hull(np.unique(np.asarray(v, dtype=np.float64), axis=0))
        out = out_dir / f"{name}_part{i:02d}.stl"
        hc.write_stl(out, p, hull)
        hulls.append(ConvexHull(load_tris(out).reshape(-1, 3)))
    return src, hulls


def metrics(src, hulls):
    """원본 대비 누락(under, 최대)과 과대(over, mean/p95/max) [mm]. 조각 내부 경계면은 제외."""
    orig_pts = hc.load_stl(src)
    tree = cKDTree(sample_surface(load_tris(src), 200000))
    sd = np.min(
        [(orig_pts @ h.equations[:, :3].T + h.equations[:, 3]).max(axis=1) for h in hulls], axis=0
    )
    under = max(0.0, sd.max()) * 1e3
    surf = []
    for i, h in enumerate(hulls):
        s = sample_surface(h.points[h.simplices], 8000)
        inside_other = np.zeros(len(s), bool)
        for j, o in enumerate(hulls):
            if j != i:
                inside_other |= (s @ o.equations[:, :3].T + o.equations[:, 3]).max(axis=1) < -1e-4
        surf.append(s[~inside_other])
    d, _ = tree.query(np.vstack(surf))
    return under, d.mean() * 1e3, np.percentile(d, 95) * 1e3, d.max() * 1e3


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--threshold", type=float, default=0.03)
    parser.add_argument("--max-pieces", type=int, default=12)
    parser.add_argument("--faces-per-piece", type=int, default=64)
    parser.add_argument("--out", type=Path, default=hc.COLLISION_DIR)
    args = parser.parse_args()
    hc.MAX_FACES = args.faces_per_piece
    args.out.mkdir(parents=True, exist_ok=True)

    for name in hc.JAWS:
        src, hulls = decompose(name, args.out, args.threshold, args.max_pieces)
        u, mean, p95, mx = metrics(src, hulls)
        faces = sum(len(h.simplices) for h in hulls)
        print(
            f"{name:30s} {len(hulls):2d} pieces, {faces:4d} faces | "
            f"under {u:.2f}  over mean/p95/max {mean:.2f}/{p95:.2f}/{mx:.2f} mm"
        )
    print(
        f"wrote {args.out} (threshold {args.threshold}, max {args.max_pieces} pieces, "
        f"<= {hc.MAX_FACES} faces/piece)"
    )


if __name__ == "__main__":
    main()
