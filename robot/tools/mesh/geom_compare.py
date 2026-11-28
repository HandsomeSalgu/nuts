"""충돌 형상 정확도 비교: 원본 STL vs 볼록 껍질 vs 박스(AABB). 단위 mm.

- 누락(under): 원본 표면 중 근사 형상 밖으로 나간 최대 거리 (0이면 원본을 완전히 감쌈)
- 과대(over): 근사 형상 표면에서 원본 표면까지의 거리 (mean / p95 / max) - 실제보다 커진 정도
- 부피비: 근사 형상 부피 / 원본 볼록 껍질 부피

사용: python3 geom_compare.py [<볼록 껍질 폴더>]   기본: robot_description/meshes/collision/so101
"""

import sys
from pathlib import Path

import numpy as np
from hull_collision import COLLISION_DIR, VISUAL_DIR, load_stl
from scipy.spatial import ConvexHull, cKDTree

N_SAMPLES = 40000
rng = np.random.default_rng(0)


def load_tris(path):
    data = open(path, "rb").read()
    n = int.from_bytes(data[80:84], "little")
    tri = np.frombuffer(
        data, dtype=np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]), count=n, offset=84
    )
    return tri["v"].reshape(-1, 3, 3).astype(np.float64)


def sample_surface(tris, n):
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
    idx = rng.choice(len(tris), n, p=area / area.sum())
    u, v = rng.random(n), rng.random(n)
    flip = u + v > 1
    u[flip], v[flip] = 1 - u[flip], 1 - v[flip]
    return a[idx] + u[:, None] * (b[idx] - a[idx]) + v[:, None] * (c[idx] - a[idx])


def box_tris(lo, hi):
    x, y, z = [lo[0], hi[0]], [lo[1], hi[1]], [lo[2], hi[2]]
    P = np.array([[x[i], y[j], z[k]] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
    h = ConvexHull(P)
    return P[h.simplices], h


def stats(approx_tris, approx_hull, orig_pts, orig_tree, hull_ref_vol):
    eq = approx_hull.equations
    under = max(0.0, float((orig_pts @ eq[:, :3].T + eq[:, 3]).max(axis=1).max()))
    d, _ = orig_tree.query(sample_surface(approx_tris, N_SAMPLES))
    return (
        under * 1e3,
        d.mean() * 1e3,
        np.percentile(d, 95) * 1e3,
        d.max() * 1e3,
        approx_hull.volume / hull_ref_vol,
    )


def fmt(s):
    return f"{s[0]:4.2f}  {s[1]:5.2f}/{s[2]:5.2f}/{s[3]:5.2f}  x{s[4]:.2f}"


def main():
    hull_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else COLLISION_DIR
    names = sorted(f.name for f in hull_dir.glob("*_hull.stl"))
    print(
        f"{'mesh':34s} | {'hull: under over(mean/p95/max) vol':40s} "
        f"| {'box: under over(mean/p95/max) vol':40s}"
    )
    rows = []
    for hname in names:
        orig = VISUAL_DIR / hname.replace("_hull.stl", ".stl")
        orig_tris = load_tris(orig)
        orig_pts = load_stl(orig)
        orig_tree = cKDTree(sample_surface(orig_tris, 200000))
        ref_vol = ConvexHull(orig_pts).volume

        h_tris = load_tris(hull_dir / hname)
        h_hull = ConvexHull(h_tris.reshape(-1, 3))
        hs = stats(h_tris, h_hull, orig_pts, orig_tree, ref_vol)

        b_tris, b_hull = box_tris(orig_pts.min(axis=0), orig_pts.max(axis=0))
        bs = stats(b_tris, b_hull, orig_pts, orig_tree, ref_vol)
        rows.append((hs, bs))
        print(f"{hname.replace('_hull.stl', ''):34s} | {fmt(hs):40s} | {fmt(bs):40s}")
    H = np.array([r[0] for r in rows])
    B = np.array([r[1] for r in rows])
    print(
        f"{'WORST':34s} | under {H[:, 0].max():.2f}  p95 {H[:, 2].max():.2f}"
        f"  max {H[:, 3].max():.2f}"
        f" | under {B[:, 0].max():.2f}  p95 {B[:, 2].max():.2f}  max {B[:, 3].max():.2f}"
    )


if __name__ == "__main__":
    main()
