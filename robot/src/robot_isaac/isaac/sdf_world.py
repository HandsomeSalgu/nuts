"""Gazebo 월드 SDF를 Isaac Sim 장면(USD)에 옮긴다.

월드 원본은 SDF 하나다 (robot_description/worlds/*.sdf). Gazebo 백업과 Isaac의 배치가
어긋나지 않도록 장면 USD는 저장소에 두지 않고, 장면을 만들 때마다 SDF에서 다시 만든다.
저장소의 USD 는 링크 하나의 겉모양(아래 a201:usd)뿐이고, 위치는 SDF 가 정한다.

옮기는 것: model/link/visual/collision 의 box·cylinder·sphere, pose, static,
inertial(질량·대각 관성), material diffuse 색.
정적 모델의 collision 은 정적 충돌체, 정적이 아닌 모델의 링크는 강체가 된다.
옮기지 않는 것: plane(장면이 바닥을 따로 만든다), light, plugin, physics 설정.
그 밖의 형상(mesh 등)이나 relative_to·degrees 가 붙은 pose 는 조용히 틀리지 않도록 오류로 멈춘다.

화면용 USD: 링크에 사용자 정의 요소 `<a201:usd uri="..."/>`가 있으면
그 USD 를 링크 아래에 참조로 붙이고, 그 링크의 visual 은 만들지 않는다 (collision 은 그대로).
같은 모델의 다른 링크(USD 에 없는 볼트 머리·마커 등)는 visual 을 그대로 그린다.
uri 는 SDF 파일 기준 상대 경로이고, USD 는 링크 좌표(m, z 위)로 맞춰 둔다.
배치는 여전히 SDF pose 로 정해진다. Gazebo(libsdformat)는 이름공간이 붙은 요소를
무시하고, 같은 링크의 visual(프리미티브)을 그린다.

체결 지점 (station_targets): 설비의 `*_target_link` 충돌 형상 중심, 접근 방향은 그 링크의 +x 축.

단독 실행 (Isaac Sim 컨테이너 안, 결과 확인용):
  ./python.sh sdf_world.py factory.sdf factory.usda
"""

import math
import os
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

SKIPPED_GEOMETRY = {"plane"}
# 사용자 정의 요소 이름공간 (factory.sdf 의 <sdf xmlns:a201="...">)
A201_NS = "https://example.com/mm-factory"
USD_TAG = f"{{{A201_NS}}}usd"


@dataclass
class Pose:
    xyz: tuple = (0.0, 0.0, 0.0)
    rpy: tuple = (0.0, 0.0, 0.0)

    def quat_wxyz(self) -> tuple:
        # SDF rpy 는 고정축 X→Y→Z 회전 (R = Rz·Ry·Rx)
        r, p, y = (a / 2 for a in self.rpy)
        cr, sr = math.cos(r), math.sin(r)
        cp, sp = math.cos(p), math.sin(p)
        cy, sy = math.cos(y), math.sin(y)
        return (
            cr * cp * cy + sr * sp * sy,
            sr * cp * cy - cr * sp * sy,
            cr * sp * cy + sr * cp * sy,
            cr * cp * sy - sr * sp * cy,
        )


@dataclass
class Shape:
    name: str
    kind: str  # box, cylinder, sphere
    dims: tuple  # box: (x, y, z), cylinder: (radius, length), sphere: (radius,)
    pose: Pose
    collision: bool
    color: tuple = (0.7, 0.7, 0.7)


@dataclass
class Link:
    name: str
    pose: Pose
    shapes: list = field(default_factory=list)
    mass: float | None = None
    inertia: tuple | None = None  # (ixx, iyy, izz)
    usd: str | None = None  # 화면용 USD 절대 경로 (a201:usd). 있으면 이 링크의 visual 대신 그린다


@dataclass
class Model:
    name: str
    pose: Pose
    static: bool
    links: list = field(default_factory=list)


def _floats(text: str) -> tuple:
    return tuple(float(v) for v in text.split())


def _pose(elem, where: str) -> Pose:
    node = elem.find("pose")
    if node is None:
        return Pose()
    if node.get("relative_to") or node.get("degrees") == "true":
        raise ValueError(f"{where}: relative_to/degrees 가 붙은 pose 는 지원하지 않는다")
    values = _floats(node.text or "")
    if len(values) != 6:
        raise ValueError(f"{where}: pose 는 x y z roll pitch yaw 6개여야 한다")
    return Pose(values[:3], values[3:])


def _shape(elem, collision: bool, where: str) -> Shape | None:
    geometry = elem.find("geometry")
    kind = geometry[0].tag
    if kind in SKIPPED_GEOMETRY:
        return None
    g = geometry[0]
    if kind == "box":
        dims = _floats(g.findtext("size"))
    elif kind == "cylinder":
        dims = (float(g.findtext("radius")), float(g.findtext("length")))
    elif kind == "sphere":
        dims = (float(g.findtext("radius")),)
    else:
        raise ValueError(f"{where}: {kind} 형상은 지원하지 않는다")
    shape = Shape(elem.get("name"), kind, dims, _pose(elem, where), collision)
    diffuse = elem.findtext("material/diffuse")
    if diffuse:
        shape.color = _floats(diffuse)[:3]
    return shape


def _link(elem, where: str, base: str) -> Link:
    link = Link(elem.get("name"), _pose(elem, where))
    usd = elem.find(USD_TAG)
    if usd is not None:
        if not usd.get("uri"):
            raise ValueError(f"{where}: a201:usd 에 uri 가 없다")
        link.usd = os.path.normpath(os.path.join(base, usd.get("uri")))
    inertial = elem.find("inertial")
    if inertial is not None:
        if inertial.find("pose") is not None:
            raise ValueError(f"{where}: inertial pose 는 지원하지 않는다")
        link.mass = float(inertial.findtext("mass"))
        inertia = inertial.find("inertia")
        if inertia is not None:
            link.inertia = tuple(float(inertia.findtext(k)) for k in ("ixx", "iyy", "izz"))
    for tag, collision in (("visual", False), ("collision", True)):
        for child in elem.findall(tag):
            shape = _shape(child, collision, f"{where}/{child.get('name')}")
            if shape:
                link.shapes.append(shape)
    return link


def parse_sdf(path: str) -> list:
    """SDF 파일의 첫 world 에서 모델 목록을 읽는다. 형상이 하나도 남지 않은 모델(바닥)은 뺀다."""
    world = ET.parse(path).getroot().find("world")
    base = os.path.dirname(os.path.abspath(path))
    models = []
    for elem in world.findall("model"):
        name = elem.get("name")
        model = Model(name, _pose(elem, name), elem.findtext("static", "false").strip() == "true")
        if elem.find(USD_TAG) is not None:
            raise ValueError(f"{name}: a201:usd 는 model 이 아니라 그 USD 가 그리는 link 안에 둔다")
        model.links = [
            _link(link, f"{name}/{link.get('name')}", base) for link in elem.findall("link")
        ]
        if any(link.shapes for link in model.links):
            models.append(model)
    return models


def _qmul(a: tuple, b: tuple) -> tuple:
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    )


def rotate(q: tuple, v: tuple) -> tuple:
    """쿼터니언(wxyz) q 로 벡터 v 를 돌린다."""
    w, x, y, z = _qmul(_qmul(q, (0.0, *v)), (q[0], -q[1], -q[2], -q[3]))
    return (x, y, z)


WORLD_ORIGIN = ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0, 0.0))


def compose(parent: tuple, pose: Pose) -> tuple:
    """(위치, 쿼터니언 wxyz) 부모 기준에 SDF Pose 를 이어 붙인다."""
    p, q = parent
    offset = rotate(q, pose.xyz)
    return (tuple(a + b for a, b in zip(p, offset, strict=True)), _qmul(q, pose.quat_wxyz()))


def station_targets(path: str) -> dict:
    """설비(station_N)별 체결 지점과 접근 방향 (월드 기준, m).

    체결 지점은 `*_target_link` 충돌 형상(볼트 머리, 너트+스터드, 스위치) 중심의 평균이고,
    접근 방향은 그 링크의 +x 축이다. 링크 pose 에 회전이 없으면 설비 +x 축이다
    (설비 앞면이 -x 라 공구는 +x 쪽으로 들어간다). station_2 는 링크를 돌려 위에서 아래로 들어간다.
    robot_moveit_config/scripts/reach_check.py 의 load_stations 와 같은 규칙이다.
    top 은 체결 지점에서 접근 방향 반대로 체결 대상 바깥면까지 거리다 (볼트 머리 높이의 절반 등,
    auto_demo 가 비트를 홈에 넣는 깊이를 잴 때 쓴다).
    """
    out = {}
    for model in parse_sdf(path):
        if not model.name.startswith("station_") or model.name.endswith("_stop_zone"):
            continue
        model_pose = compose(WORLD_ORIGIN, model.pose)
        placed, approaches = [], []  # (형상, 월드 중심, 월드 자세)
        for link in model.links:
            shapes = [s for s in link.shapes if s.collision]
            if not link.name.endswith("_target_link") or not shapes:
                continue
            link_pose = compose(model_pose, link.pose)
            placed += [(s, *compose(link_pose, s.pose)) for s in shapes]
            approaches.append(rotate(link_pose[1], (1.0, 0.0, 0.0)))
        if not placed:
            continue
        if any(math.dist(a, approaches[0]) > 1e-6 for a in approaches):
            raise ValueError(f"{model.name}: 체결 대상 링크마다 접근 방향(+x)이 다르다")
        a = approaches[0]
        target = tuple(sum(c[i] for _, c, _ in placed) / len(placed) for i in range(3))
        # top: 체결 지점에서 접근 방향 반대로 체결 대상 바깥면(공구가 먼저 닿는 면,
        # 볼트 머리 윗면)까지 거리
        top = max(
            _half_extent(s, q, a)
            - sum((ci - ti) * ai for ci, ti, ai in zip(c, target, a, strict=True))
            for s, c, q in placed
        )
        out[model.name] = {"target": target, "approach": a, "top": top}
    return out


def _half_extent(shape: Shape, q: tuple, axis: tuple) -> float:
    """형상(월드 자세 q, wxyz)을 단위 벡터 axis 위로 투영한 길이의 절반."""
    local = [rotate(q, e) for e in ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))]
    dot = [abs(sum(u * v for u, v in zip(e, axis, strict=True))) for e in local]
    if shape.kind == "box":
        return sum(d * size / 2 for d, size in zip(dot, shape.dims, strict=True))
    if shape.kind == "cylinder":
        radius, length = shape.dims
        return dot[2] * length / 2 + math.sqrt(max(0.0, 1 - dot[2] ** 2)) * radius
    return shape.dims[0]


def _set_xform(xformable, pose: Pose, scale: tuple | None = None) -> None:
    from pxr import Gf

    xformable.ClearXformOpOrder()
    xformable.AddTranslateOp().Set(Gf.Vec3d(*pose.xyz))
    xformable.AddOrientOp().Set(Gf.Quatf(*pose.quat_wxyz()))
    if scale:
        xformable.AddScaleOp().Set(Gf.Vec3f(*scale))


def _define_shape(stage, link_path: str, shape: Shape):
    from pxr import Gf, Tf, UsdGeom, UsdPhysics, Vt

    path = f"{link_path}/{Tf.MakeValidIdentifier(shape.name)}"
    if stage.GetPrimAtPath(path):
        path += "_collision" if shape.collision else "_visual"
    scale = None
    if shape.kind == "box":
        geom = UsdGeom.Cube.Define(stage, path)
        geom.CreateSizeAttr(1.0)
        half = (0.5, 0.5, 0.5)
        scale = shape.dims
    elif shape.kind == "cylinder":
        radius, length = shape.dims
        geom = UsdGeom.Cylinder.Define(stage, path)
        geom.CreateRadiusAttr(radius)
        geom.CreateHeightAttr(length)
        geom.CreateAxisAttr(UsdGeom.Tokens.z)
        half = (radius, radius, length / 2)
    else:
        (radius,) = shape.dims
        geom = UsdGeom.Sphere.Define(stage, path)
        geom.CreateRadiusAttr(radius)
        half = (radius, radius, radius)
    geom.CreateExtentAttr(Vt.Vec3fArray([Gf.Vec3f(*(-h for h in half)), Gf.Vec3f(*half)]))
    _set_xform(geom, shape.pose, scale)
    if shape.collision:
        # 충돌 형상은 물리에만 쓰고 화면에는 그리지 않는다 (SDF와 같이 visual 이 따로 있다)
        geom.CreatePurposeAttr(UsdGeom.Tokens.guide)
        UsdPhysics.CollisionAPI.Apply(geom.GetPrim())
    else:
        geom.CreateDisplayColorAttr(Vt.Vec3fArray([Gf.Vec3f(*shape.color)]))
    return geom


def add_world(stage, sdf_path: str, root: str = "/World/factory") -> int:
    """SDF 월드를 stage 의 root 아래에 만든다. 만든 모델 수를 돌려준다."""
    from pxr import Gf, UsdGeom, UsdPhysics

    models = parse_sdf(sdf_path)
    UsdGeom.Xform.Define(stage, root)
    for model in models:
        model_path = f"{root}/{model.name}"
        _set_xform(UsdGeom.Xform.Define(stage, model_path), model.pose)
        for link in model.links:
            link_path = f"{model_path}/{link.name}"
            xform = UsdGeom.Xform.Define(stage, link_path)
            _set_xform(xform, link.pose)
            if link.usd:
                if not os.path.isfile(link.usd):
                    raise FileNotFoundError(
                        f"{model.name}/{link.name}: a201:usd 파일이 없다: {link.usd}"
                    )
                visual = UsdGeom.Xform.Define(stage, f"{link_path}/usd_visual")
                visual.GetPrim().GetReferences().AddReference(link.usd)
            if not model.static:
                UsdPhysics.RigidBodyAPI.Apply(xform.GetPrim())
                if link.mass is not None:
                    mass = UsdPhysics.MassAPI.Apply(xform.GetPrim())
                    mass.CreateMassAttr(link.mass)
                    if link.inertia:
                        mass.CreateDiagonalInertiaAttr(Gf.Vec3f(*link.inertia))
            for shape in link.shapes:
                if link.usd and not shape.collision:
                    continue  # 화면은 usd_visual 이 그린다
                _define_shape(stage, link_path, shape)
    return len(models)


def main(argv: list) -> int:
    if len(argv) != 3:
        print("사용법: sdf_world.py <입력.sdf> <출력.usda>", file=sys.stderr)
        return 2
    # Isaac Sim 컨테이너의 python.sh 에서는 SimulationApp 을 띄워야 pxr 을 불러올 수 있다
    from isaacsim import SimulationApp

    app = SimulationApp({"headless": True})
    from pxr import Usd, UsdGeom

    stage = Usd.Stage.CreateNew(argv[2])
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    count = add_world(stage, argv[1])
    stage.SetDefaultPrim(stage.GetPrimAtPath("/World"))
    stage.GetRootLayer().Save()
    print(f"{argv[2]}: 모델 {count}개")
    app.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
