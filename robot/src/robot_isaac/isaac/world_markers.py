#!/usr/bin/env python3
"""월드 SDF의 visual 형상을 MarkerArray(/world_markers)로 한 번 내보낸다.

Isaac 장면은 ROS 토픽으로 나가지 않으므로, Foxglove·웹 관제에서 공장 배치를 보려면
따로 내보내야 한다.
Isaac 장면과 같은 SDF를 같은 파서(sdf_world.py)로 읽으므로 배치가 어긋나지 않는다.
도구처럼 움직이는 물체도 SDF의 처음 위치에 고정해 그린다 (실제 위치는 반영하지 않음).

  ros2 run robot_isaac world_markers.py --ros-args -p frame_id:=odom
"""

import os

import rclpy
from ament_index_python.packages import get_package_share_directory
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from sdf_world import WORLD_ORIGIN, compose, parse_sdf
from visualization_msgs.msg import Marker, MarkerArray


def build_markers(sdf_path: str, frame_id: str) -> MarkerArray:
    out = MarkerArray()
    for model in parse_sdf(sdf_path):
        model_pose = compose(WORLD_ORIGIN, model.pose)
        for link in model.links:
            link_pose = compose(model_pose, link.pose)
            for shape in link.shapes:
                if shape.collision:
                    continue
                (px, py, pz), (qw, qx, qy, qz) = compose(link_pose, shape.pose)
                m = Marker()
                m.header.frame_id = frame_id
                m.ns = model.name
                m.id = len(out.markers)
                m.action = Marker.ADD
                if shape.kind == "box":
                    m.type = Marker.CUBE
                    m.scale.x, m.scale.y, m.scale.z = shape.dims
                elif shape.kind == "cylinder":
                    radius, length = shape.dims
                    m.type = Marker.CYLINDER
                    m.scale.x = m.scale.y = 2 * radius
                    m.scale.z = length
                else:
                    m.type = Marker.SPHERE
                    m.scale.x = m.scale.y = m.scale.z = 2 * shape.dims[0]
                m.pose.position.x, m.pose.position.y, m.pose.position.z = px, py, pz
                m.pose.orientation.w, m.pose.orientation.x = qw, qx
                m.pose.orientation.y, m.pose.orientation.z = qy, qz
                m.color.r, m.color.g, m.color.b = shape.color
                m.color.a = 1.0
                out.markers.append(m)
    return out


class WorldMarkers(Node):
    def __init__(self):
        super().__init__("world_markers")
        default_sdf = os.path.join(
            get_package_share_directory("robot_description"), "worlds", "factory.sdf"
        )
        sdf = self.declare_parameter("sdf", default_sdf).value
        # 로봇이 월드 원점에서 출발하면 odom 이 월드와 같다.
        # moveit_isaac.launch.py 는 world → odom(스폰 자세) TF 를 내고 world 로 띄운다.
        # SLAM 이 들어오면 map 으로 바꾼다
        frame_id = self.declare_parameter("frame_id", "odom").value
        markers = build_markers(sdf, frame_id)
        # 늦게 붙은 구독자(Foxglove·rosbridge)도 받도록 마지막 메시지를 남긴다
        qos = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_publisher(MarkerArray, "world_markers", qos).publish(markers)
        self.get_logger().info(f"{sdf}: {len(markers.markers)} markers in {frame_id}")


def main():
    rclpy.init()
    node = WorldMarkers()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
