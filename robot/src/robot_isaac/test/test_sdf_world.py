"""sdf_world 의 SDF 읽기 단위 테스트 (Isaac·ROS 없이). 저장소 루트에서 `pytest -q`."""

import math
import os
import sys

import pytest

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "isaac"))

import sdf_world as sw  # noqa: E402

FACTORY = os.path.join(HERE, "..", "..", "robot_description", "worlds", "factory.sdf")


def models():
    return {m.name: m for m in sw.parse_sdf(FACTORY)}


def links(model):
    return {link.name: link for link in model.links}


class TestDemoEquipment:
    """station_2 = 시연 모형 설비."""

    def test_body_link_has_the_usd_and_the_file_exists(self):
        usd = links(models()["station_2"])["station_2_link"].usd
        assert usd.endswith(os.path.join("meshes", "visual", "equipment", "demo_equipment.usdz"))
        assert os.path.isfile(usd)

    def test_bolt_link_has_the_cross_head_usd(self):
        # 십자 홈 냄비머리 볼트. 링크 좌표: 원점 = 머리 중심, +x = 아래
        usd = links(models()["station_2"])["station_2_target_link"].usd
        assert usd.endswith(os.path.join("meshes", "visual", "equipment", "bolt_m4_pan_ph2.usdc"))
        assert os.path.isfile(usd)

    def test_no_other_link_has_a_usd(self):
        # 마커·센서는 조립 모델에 없어 Isaac 도 visual 프리미티브로 그린다
        others = [
            (m.name, link.name)
            for m in models().values()
            for link in m.links
            if link.usd and link.name not in ("station_2_link", "station_2_target_link")
        ]
        assert others == []

    def test_target_is_the_top_bolt_approached_from_above(self):
        t = sw.station_targets(FACTORY)["station_2"]
        # 볼트 머리 중심: 설비 좌표 (0.2908, -0.014, 0.14555).
        # 설비는 (1.4258, -0.014) 에 180° 돌려 놓았다
        assert t["target"] == pytest.approx((1.135, 0.0, 0.14555), abs=1e-4)
        assert t["approach"] == pytest.approx((0.0, 0.0, -1.0), abs=1e-9)
        # 머리 윗면은 중심에서 머리 높이(3.1 mm)의 절반 위
        assert t["top"] == pytest.approx(0.00155, abs=1e-9)

    def test_bolt_is_210_mm_ahead_of_the_demo_stop(self):
        # 시연 정차 위치 0.925 (auto_demo stop_offset, sim_mission spawn).
        # 5축 팔이라 볼트가 멀면 비트를 수직으로 못 세운다
        assert sw.station_targets(FACTORY)["station_2"]["target"][0] - 0.925 == pytest.approx(0.21)

    def test_bolt_head_sits_on_the_clamp_bar(self):
        m = models()["station_2"]
        bar = next(
            s for s in links(m)["station_2_link"].shapes if s.name == "end_clamp_bar_collision"
        )
        target = links(m)["station_2_target_link"]
        (head,) = [s for s in target.shapes if s.collision]
        bar_top = bar.pose.xyz[2] + bar.dims[2] / 2
        assert target.pose.xyz[2] - head.dims[1] / 2 == pytest.approx(bar_top, abs=1e-6)

    def test_stop_zone_ends_before_the_equipment(self):
        m = models()
        zone = m["station_2_stop_zone"]
        (zone_box,) = [s for link in zone.links for s in link.shapes]
        plate = next(
            s
            for s in links(m["station_2"])["station_2_link"].shapes
            if s.name == "base_plate_collision"
        )
        equipment_front = m["station_2"].pose.xyz[0] - plate.dims[0] / 2  # 180° 돌려 +x 끝이 앞
        assert zone.pose.xyz[0] + zone_box.dims[0] / 2 < equipment_front

    def test_other_stations_still_approach_along_their_x(self):
        t = sw.station_targets(FACTORY)
        assert t["station_1"]["approach"] == pytest.approx((1.0, 0.0, 0.0), abs=1e-9)
        assert t["station_3"]["approach"] == pytest.approx((1.0, 0.0, 0.0), abs=1e-9)

    def test_body_sits_on_the_floor(self):
        body = links(models()["station_2"])["station_2_link"]
        bottoms = [
            s.pose.xyz[2] - s.dims[2] / 2 for s in body.shapes if s.collision and s.kind == "box"
        ]
        assert min(bottoms) == pytest.approx(0.0, abs=1e-9)

    def test_every_collision_has_a_matching_visual_for_gazebo(self):
        for link in models()["station_2"].links:
            col = {s.name.removesuffix("_collision") for s in link.shapes if s.collision}
            vis = {s.name.removesuffix("_visual") for s in link.shapes if not s.collision}
            assert col <= vis, link.name


def write_world(tmp_path, model_inner, link_inner="", target=""):
    sdf = tmp_path / "w.sdf"
    sdf.write_text(
        f'<sdf version="1.9" xmlns:a201="{sw.A201_NS}"><world name="w">'
        '<model name="station_9"><static>true</static><pose>1 0 0 0 0 1.5707963267948966</pose>'
        f"{model_inner}"
        f'<link name="l">{link_inner}<collision name="c"><geometry><box><size>1 1 1</size></box>'
        "</geometry></collision></link>"
        f"{target}</model></world></sdf>",
        encoding="utf-8",
    )
    return str(sdf)


def target_link(pose="0 0 0 0 0 0", name="station_9_target_link"):
    return (
        f'<link name="{name}"><pose>{pose}</pose><collision name="t"><pose>0.1 0 0 0 0 0</pose>'
        "<geometry><sphere><radius>0.01</radius></sphere></geometry></collision></link>"
    )


class TestUsdElement:
    def test_uri_is_relative_to_the_sdf_file(self, tmp_path):
        path = write_world(tmp_path, "", '<a201:usd uri="../assets/x.usdz" />')
        (m,) = sw.parse_sdf(path)
        assert m.links[0].usd == os.path.normpath(str(tmp_path / ".." / "assets" / "x.usdz"))

    def test_missing_uri_is_an_error(self, tmp_path):
        with pytest.raises(ValueError, match="uri"):
            sw.parse_sdf(write_world(tmp_path, "", "<a201:usd />"))

    def test_usd_on_the_model_is_an_error(self, tmp_path):
        with pytest.raises(ValueError, match="link"):
            sw.parse_sdf(write_world(tmp_path, '<a201:usd uri="x.usdz" />'))

    def test_without_the_element_there_is_no_usd(self, tmp_path):
        (m,) = sw.parse_sdf(write_world(tmp_path, ""))
        assert m.links[0].usd is None


class TestApproach:
    """접근 방향 = 체결 대상 링크의 +x (월드 기준)."""

    def test_unrotated_target_link_follows_the_model_x(self, tmp_path):
        t = sw.station_targets(write_world(tmp_path, "", target=target_link()))["station_9"]
        # 설비가 z 로 90° 돌아 있어 설비 +x = 월드 +y
        assert t["approach"] == pytest.approx((0.0, 1.0, 0.0), abs=1e-9)
        assert t["target"] == pytest.approx((1.0, 0.1, 0.0), abs=1e-9)

    def test_rotated_target_link_points_down(self, tmp_path):
        link = target_link("0 0 0.2 0 1.5707963267948966 0")
        t = sw.station_targets(write_world(tmp_path, "", target=link))["station_9"]
        assert t["approach"] == pytest.approx((0.0, 0.0, -1.0), abs=1e-9)
        assert t["target"] == pytest.approx((1.0, 0.0, 0.1), abs=1e-9)  # 링크 +x 0.1 = 아래로 0.1

    def test_target_links_must_agree(self, tmp_path):
        links_xml = target_link() + target_link(
            "0 0 0 0 1.5707963267948966 0", "station_9_b_target_link"
        )
        with pytest.raises(ValueError, match="접근 방향"):
            sw.station_targets(write_world(tmp_path, "", target=links_xml))


def test_quat_of_x_axis_cylinder_turns_z_onto_x():
    # 설비 막대는 rpy (0, pi/2, 0) 원기둥: 원기둥 축(z)이 x 로 가야 한다
    q = sw.Pose((0, 0, 0), (0, math.pi / 2, 0)).quat_wxyz()
    assert sw.rotate(q, (0.0, 0.0, 1.0)) == pytest.approx((1.0, 0.0, 0.0), abs=1e-12)


class TestTop:
    """top = 체결 지점에서 접근 방향 반대로 체결 대상 바깥면까지 거리."""

    def top(self, tmp_path, geometry, shape_rpy="0 0 0"):
        link = (
            '<link name="station_9_target_link"><pose>0 0 0 0 1.5707963267948966 0</pose>'
            f'<collision name="t"><pose>0 0 0 {shape_rpy}</pose><geometry>{geometry}</geometry>'
            "</collision></link>"
        )
        return sw.station_targets(write_world(tmp_path, "", target=link))["station_9"]["top"]

    def test_sphere(self, tmp_path):
        assert self.top(tmp_path, "<sphere><radius>0.01</radius></sphere>") == pytest.approx(0.01)

    def test_box_is_measured_along_the_approach(self, tmp_path):
        # 링크 +x 가 접근 방향(아래)이라 상자 x 크기의 절반
        box = "<box><size>0.004 0.03 0.05</size></box>"
        assert self.top(tmp_path, box) == pytest.approx(0.002)

    def test_cylinder_along_and_across_the_approach(self, tmp_path):
        cyl = "<cylinder><radius>0.004</radius><length>0.0031</length></cylinder>"
        # 축이 접근 방향과 나란하면 길이의 절반, 수직이면 반지름
        assert self.top(tmp_path, cyl, "0 1.5707963267948966 0") == pytest.approx(0.00155)
        assert self.top(tmp_path, cyl) == pytest.approx(0.004)
