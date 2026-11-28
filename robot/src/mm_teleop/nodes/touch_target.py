#!/usr/bin/env python3
"""터치 위치 노드. 팔을 움직이지 않는다 (읽기만, 안전 코드 아님).

  /teleop/locate (mm_interfaces/TeleopLocate): 손목 색 영상 화소 (u, v) → 팔 받침(arm_base_link)
      기준 점, 카메라 거리, 갈 수 있는지와 목표 TCP. 움직임은 teleop_node 가 TeleopCommand
      SPACE_POINT 로 한다 (README 질문 18~26)
  /teleop/aim (mm_interfaces/TeleopAim): 공구 축과 그 축이 표면에 닿는 곳의 화소, aim_rate 로
  depth_topic: 색 영상에 맞춘 깊이 영상 (16UC1 mm 또는 32FC1 m)
  info_topic: 그 영상의 camera_info (K)
  /joint_states: 팔이 서 있는지 보고, 갈 수 있는지 볼 때 시작 자세로 쓴다
  /robot_description: 관절 범위와 TCP 사슬 (teleop_node 와 같이 읽는다)
  TF: 깊이 영상 좌표계 → arm_base_link, gripper_frame_link → 깊이 영상 좌표계
      (robot_state_publisher 가 관절 값과 URDF 로 낸다)

계산은 touch_locate.py (README 질문 20~22). 매개변수:
  joint_min, joint_max, tcp_min_z, tcp_min_radius, tcp_keepout, point_standoff:
      teleop_node 와 같은 config/teleop.yaml 을 받는다
  depth_topic (기본 /wrist/aligned_depth_to_color/image_raw)
  info_topic (기본 /wrist/aligned_depth_to_color/camera_info)
  aim_rate [Hz] (기본 5)
  aim_min_distance [m]: TCP 에서 이보다 가까운 곳은 표면으로 보지 않는다 (기본 0)

  ros2 launch robot_moveit_config teleop_real.launch.py camera:=true touch:=true
  ros2 service call /teleop/locate mm_interfaces/srv/TeleopLocate "{u: 320, v: 240}"
"""

import math
import os
import sys
import time
from collections import deque
from xml.etree.ElementTree import ParseError

import rclpy
from geometry_msgs.msg import Point
from mm_interfaces.msg import TeleopAim
from mm_interfaces.srv import TeleopLocate
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from rclpy.time import Time
from sensor_msgs.msg import CameraInfo, Image, JointState
from std_msgs.msg import String
from tf2_ros import Buffer, TransformException, TransformListener

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import teleop_ik as ik  # noqa: E402
import teleop_motion as tm  # noqa: E402
import teleop_point as tp  # noqa: E402
import touch_locate as tl  # noqa: E402

DEPTH_TOPIC = (
    "/wrist/aligned_depth_to_color/image_raw"  # realsense2_camera align_depth (이름 wrist)
)
INFO_TOPIC = "/wrist/aligned_depth_to_color/camera_info"
AIM_RATE = 5.0  # [Hz]
HISTORY = (
    500  # 관절 측정값을 이만큼 둔다 (100 Hz 여도 5 s, MOTION_WINDOW + MAX_IMAGE_AGE 보다 길다)
)


class TouchTarget(Node):
    def __init__(self):
        super().__init__("touch_target")
        n = len(tm.ARM_JOINTS)
        self.joint_min = list(self.declare_parameter("joint_min", [-math.inf] * n).value)
        self.joint_max = list(self.declare_parameter("joint_max", [math.inf] * n).value)
        self.min_z = float(self.declare_parameter("tcp_min_z", ik.MIN_Z).value)
        self.min_radius = float(self.declare_parameter("tcp_min_radius", ik.MIN_RADIUS).value)
        self.standoff = float(self.declare_parameter("point_standoff", tp.POINT_STANDOFF).value)
        # teleop_node 와 같은 터치 이동 방식 (vertical / keep). 갈 수 있는지를 그 방식으로 본다
        self.approach = str(self.declare_parameter("point_approach", tp.VERTICAL).value)
        keepout_values = self.declare_parameter("tcp_keepout", ik.KEEPOUT_NONE).value
        self.keepout, keepout_error = ik.keepout_from_params(keepout_values)
        error = ik.check_params(ik.V_LINEAR, ik.V_PITCH, self.min_z, self.min_radius)
        self.forward = float(self.declare_parameter("point_forward", 0.0).value)
        error = error or keepout_error
        error = error or tp.check_params(self.standoff, self.approach, self.forward)
        depth_topic = self.declare_parameter("depth_topic", DEPTH_TOPIC).value
        info_topic = self.declare_parameter("info_topic", INFO_TOPIC).value
        aim_rate = float(self.declare_parameter("aim_rate", AIM_RATE).value)
        self.aim_min = float(self.declare_parameter("aim_min_distance", 0.0).value)
        if not error and not 0.0 < aim_rate <= 30.0:
            error = f"aim_rate 는 0 보다 크고 30 Hz 이하여야 한다: {aim_rate}"
        if not error and not 0.0 <= self.aim_min <= tl.AIM_MAX:
            error = f"aim_min_distance 는 0 이상 {tl.AIM_MAX} m 이하여야 한다: {self.aim_min}"
        if error:
            raise ValueError(error)
        self.depth_msg = None  # 마지막 깊이 영상 (sensor_msgs/Image). 쓸 때 배열로 바꾼다
        self.depth_rx = 0.0  # 그것을 받은 시각 [s] 단조 시계
        self.camera = None  # (K 9개, width, height)
        self.history = deque(maxlen=HISTORY)  # (받은 시각 [s], 관절 → 위치 [rad])
        self.chain = None
        self.ranges = None
        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)
        sensor = qos_profile_sensor_data  # 최신 것만 쓴다. reliable 발행자와도 붙는다
        # 깊이 영상은 마지막 한 장만 쓰므로 대기열도 한 장 (밀린 영상을 풀어 읽느라 관절값 처리가
        # 늦어지지 않게, -185)
        latest = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.create_subscription(Image, depth_topic, self._on_depth, latest)
        self.create_subscription(CameraInfo, info_topic, self._on_info, sensor)
        self.create_subscription(JointState, "joint_states", self._on_state, 50)
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(String, "robot_description", self._on_urdf, latched)
        self.create_service(TeleopLocate, "teleop/locate", self._on_locate)
        self.aim_pub = self.create_publisher(TeleopAim, "teleop/aim", 1)
        self.create_timer(1.0 / aim_rate, self._publish_aim)
        self.get_logger().info(
            f"깊이 {depth_topic}, standoff {self.standoff} m, 다가가기 {self.approach}, "
            f"앞 보정 {self.forward} m"
        )
        self.get_logger().info(ik.describe_workspace(self.min_z, self.min_radius, self.keepout))

    def _on_depth(self, msg: Image):
        self.depth_msg, self.depth_rx = msg, time.monotonic()

    def _on_info(self, msg: CameraInfo):
        k = tuple(float(x) for x in msg.k)
        if not (k[0] > 0.0 and k[4] > 0.0):
            self.get_logger().error(
                f"camera_info K 가 비었음 (fx {k[0]}, fy {k[4]})", throttle_duration_sec=5.0
            )
            return
        self.camera = (k, msg.width, msg.height)

    def _on_state(self, msg: JointState):
        positions = dict(zip(msg.name, msg.position, strict=False))
        self.history.append((time.monotonic(), positions))

    def _on_urdf(self, msg: String):
        try:
            urdf = tm.urdf_limits(msg.data)
            chain, chain_error = ik.chain_from_urdf(msg.data)
        except (ParseError, ValueError, AttributeError, TypeError) as e:
            self.get_logger().error(f"/robot_description 을 읽지 못함: {type(e).__name__}: {e}")
            return
        ranges, error = tm.effective_ranges(urdf, self.joint_min, self.joint_max)
        if chain_error or error:
            self.get_logger().error(f"갈 수 있는지 볼 수 없음: {chain_error or error}")
            return
        self.chain, self.ranges = chain, ranges

    def _depth(self):
        """(깊이 [m] 배열, K) 또는 None. 형식이 틀리면 로그를 남긴다."""
        msg = self.depth_msg
        if msg is None or self.camera is None:
            return None
        k, width, height = self.camera
        depth = tl.depth_image(
            msg.encoding, msg.width, msg.height, msg.step, msg.data, bool(msg.is_bigendian)
        )
        if depth is None or depth.shape != (height, width):
            self.get_logger().error(
                f"깊이 영상을 쓸 수 없음: {msg.encoding} {msg.width}x{msg.height}, "
                f"camera_info {width}x{height}",
                throttle_duration_sec=5.0,
            )
            return None
        return depth, k

    def _lookup(self, target: str, source: str):
        """source → target 4x4 (가장 최근 값). 없으면 None."""
        try:
            tf = self.tf_buffer.lookup_transform(target, source, Time())
        except TransformException as e:
            self.get_logger().warn(f"TF {source} → {target} 없음: {e}", throttle_duration_sec=5.0)
            return None
        t, r = tf.transform.translation, tf.transform.rotation
        return tl.matrix((t.x, t.y, t.z), (r.x, r.y, r.z, r.w))

    def _on_locate(self, req, res):
        res.distance = math.nan
        reason = self._locate(req.u, req.v, res)
        res.ok, res.reason = not reason, reason
        p, g = res.point, res.goal
        if reason:
            detail = ""
            if reason == tl.NO_JOINT_STATE:  # 원인을 바로 보게 마지막 관절값 나이를 남긴다 (-185)
                now = time.monotonic()
                last = self.history[-1][0] if self.history else None
                age = f"{now - last:.3f} s" if last is not None else "없음"
                detail = f" (마지막 관절값 {age} 전, 기준 {tl.MAX_STATE_GAP} s)"
            self.get_logger().info(f"locate ({req.u:.0f}, {req.v:.0f}): {reason}{detail}")
        else:
            reach = "갈 수 있음" if res.reachable else f"못 감 {res.unreachable}"
            self.get_logger().info(
                f"locate ({req.u:.0f}, {req.v:.0f}): 점 ({p.x:.4f}, {p.y:.4f}, {p.z:.4f}) m, "
                f"거리 {res.distance:.4f} m, 목표 ({g.x:.4f}, {g.y:.4f}, {g.z:.4f}) m, {reach}"
            )
        return res

    def _locate(self, u: float, v: float, res) -> str:
        """응답을 채우고 거부 사유를 돌려준다 (찾으면 빈 문자열). 순서는 README 질문 21."""
        now = time.monotonic()
        if self.depth_msg is None or self.camera is None:
            return tl.NOT_READY
        if now - self.depth_rx > tl.MAX_IMAGE_AGE:
            return tl.STALE_IMAGE
        loaded = self._depth()
        if loaded is None:
            return tl.NOT_READY
        depth, k = loaded
        reason, camera_point, distance = tl.pixel_point(depth, k, u, v)
        res.distance = distance
        if reason:
            return reason
        motion = tl.joint_motion(list(self.history), self.depth_rx - tl.MOTION_WINDOW, now)
        if motion is None:
            return tl.NO_JOINT_STATE
        if motion > tl.MAX_MOTION:
            return tl.ARM_MOVING
        to_base = self._lookup(ik.BASE_LINK, self.depth_msg.header.frame_id)
        if to_base is None:
            return tl.NO_TRANSFORM
        point = tl.transform(to_base, camera_point)
        res.point = Point(x=float(point[0]), y=float(point[1]), z=float(point[2]))
        reach = tl.check_reach(
            self.chain,
            self.history[-1][1],
            point,
            self.ranges,
            self.min_z,
            self.min_radius,
            self.standoff,
            self.keepout,
            self.approach,
            self.forward,
        )
        res.reachable, res.unreachable = reach.reachable, reach.reason
        if reach.vertical is not None:  # above: 도착한 뒤 수직까지 숙일 수 있는지 (로그만)
            self.get_logger().info(
                "도착 뒤 수직 정렬 " + ("가능" if reach.vertical else "불가 (걸린 곳까지만 숙임)")
            )
        if reach.goal is not None:
            res.goal = Point(x=float(reach.goal[0]), y=float(reach.goal[1]), z=float(reach.goal[2]))
        return ""

    def _publish_aim(self):
        if self.depth_msg is None or time.monotonic() - self.depth_rx > tl.MAX_IMAGE_AGE:
            return
        loaded = self._depth()
        if loaded is None:
            return
        depth, k = loaded
        # TCP 는 주축(wrist_roll) 축 위에 있고 접근 방향이 그 축이라 주축이 돌아도 그대로다
        tcp = self._lookup(self.depth_msg.header.frame_id, ik.TCP_LINK)
        if tcp is None:
            return
        aimed = tl.aim(tcp[:3, 3], tcp[:3, 2], k, depth, self.aim_min)
        msg = TeleopAim(width=depth.shape[1], height=depth.shape[0])
        msg.axis_u = [u for u, _ in aimed.axis]
        msg.axis_v = [v for _, v in aimed.axis]
        if aimed.hit is not None:
            msg.hit = True
            msg.hit_u, msg.hit_v, msg.hit_distance = aimed.hit
        self.aim_pub.publish(msg)


def main():
    rclpy.init()
    node = TouchTarget()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
