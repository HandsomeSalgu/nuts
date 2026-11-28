#!/usr/bin/env python3
"""시연 에피소드 기록기: 서비스로 시작·종료하고 지정 토픽만 rosbag2(MCAP)에 쓴다.

실물 팔·Isaac 팔 공용. 출처는 파라미터 source(sim/real)로 정하고 episode.json 에 남긴다.
변환기(tools/dataset)가 이 폴더를 LeRobot 데이터셋(형식)으로 바꾼다.

  ros2 run mm_connectivity recorder.py --ros-args --params-file config/recorder.yaml -p source:=sim
  ros2 service call /recorder/start_episode mm_interfaces/srv/StartEpisode "{task: fasten_bolt}"
  ros2 service call /recorder/stop_episode mm_interfaces/srv/StopEpisode "{outcome: 0}"

메시지 시각은 받은 시각(노드 시계, use_sim_time 이면 시뮬 시간)이다. 직렬화된 그대로 쓰므로
메시지 타입을 몰라도 된다. 영상은 원본 그대로라 크다 (640×480 RGB 30fps ≈ 27 MB/s).
"""

import json
import os
import shutil
import sys
from datetime import UTC, datetime

import rclpy
import rosbag2_py
from mm_interfaces.srv import StartEpisode, StopEpisode
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from rosidl_runtime_py.utilities import get_message

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from recorder_core import (  # noqa: E402
    METADATA_FILE,
    OUTCOMES,
    Episode,
    make_episode_id,
    resolve_topics,
    subscribe_reliable,
    validate_start,
)


class Recorder(Node):
    def __init__(self):
        super().__init__("recorder")
        self.source = self.declare_parameter("source", "sim").value
        self.output_dir = os.path.expanduser(
            self.declare_parameter("output_dir", "~/episodes").value
        )
        self.topics = list(self.declare_parameter("topics", [""]).value)
        self.require_all = self.declare_parameter("require_all", True).value
        self.writer = None
        self.episode = None
        self.subs = []
        self.create_service(StartEpisode, "recorder/start_episode", self._on_start)
        self.create_service(StopEpisode, "recorder/stop_episode", self._on_stop)
        self.get_logger().info(f"source={self.source} 출력={self.output_dir} 토픽={self.topics}")

    def _now_ns(self) -> int:
        return self.get_clock().now().nanoseconds

    def _on_start(self, req, res):
        res.success = False
        if self.episode:
            res.message = f"이미 기록 중: {self.episode.id}"
            return res
        split, err = validate_start(req.task, req.split, self.source)
        if err:
            res.message = err
            return res
        wanted = [t for t in self.topics if t]
        found, missing, ambiguous = resolve_topics(wanted, self.get_topic_names_and_types())
        if ambiguous:
            res.message = f"타입이 여러 개인 토픽: {ambiguous}"
            return res
        if missing and self.require_all:
            res.message = f"발행자가 없는 토픽: {missing}"
            return res
        if not found:
            res.message = "기록할 토픽이 없음"
            return res

        episode_id = make_episode_id(datetime.now(UTC), self.source, req.task)
        path = os.path.join(self.output_dir, episode_id)
        os.makedirs(self.output_dir, exist_ok=True)
        writer = rosbag2_py.SequentialWriter()
        writer.open(
            rosbag2_py.StorageOptions(uri=path, storage_id="mcap"),
            rosbag2_py.ConverterOptions("", ""),
        )
        for i, (name, type_) in enumerate(found.items()):
            writer.create_topic(rosbag2_py.TopicMetadata(i, name, type_, "cdr"))
        self.writer = writer
        self.episode = Episode(
            episode_id,
            path,
            self.source,
            req.task.strip(),
            split,
            req.operator_name,
            req.notes,
            found,
            self._now_ns(),
        )
        for name, type_ in found.items():
            self.subs.append(self._subscribe(name, type_))

        res.success, res.episode_id, res.path = True, episode_id, path
        res.message = f"빠진 토픽: {missing}" if missing else ""
        self.get_logger().info(f"기록 시작 {episode_id} ({len(found)}개 토픽) {res.message}")
        return res

    def _subscribe(self, name, type_):
        reliable = subscribe_reliable(
            [
                p.qos_profile.reliability == ReliabilityPolicy.RELIABLE
                for p in self.get_publishers_info_by_topic(name)
            ]
        )
        qos = QoSProfile(
            depth=100,
            reliability=ReliabilityPolicy.RELIABLE if reliable else ReliabilityPolicy.BEST_EFFORT,
        )

        def on_msg(data, topic=name):
            if self.writer:
                now = self._now_ns()
                self.writer.write(topic, data, now)
                self.episode.add(topic, now)

        return self.create_subscription(get_message(type_), name, on_msg, qos, raw=True)

    def _on_stop(self, req, res):
        res.success = False
        if not self.episode:
            res.message = "기록 중이 아님"
            return res
        if req.outcome not in OUTCOMES:
            res.message = f"outcome 값이 잘못됨: {req.outcome}"
            return res
        ep, meta = self._close(req.outcome, req.notes)
        res.success, res.episode_id = True, ep.id
        res.duration = meta["duration"]
        res.message_count = sum(meta["message_counts"].values())
        if req.outcome == StopEpisode.Request.DISCARD:
            shutil.rmtree(ep.path, ignore_errors=True)
            res.message = "버림 (폴더 삭제)"
        else:
            res.path = ep.path
        self.get_logger().info(
            f"기록 종료 {ep.id} {meta['outcome']} {res.duration:.1f}s {meta['message_counts']}"
        )
        return res

    def _close(self, outcome, notes):
        for sub in self.subs:
            self.destroy_subscription(sub)
        self.subs = []
        self.writer.close()
        self.writer = None
        ep, self.episode = self.episode, None
        meta = ep.finish(outcome, notes, self._now_ns())
        if os.path.isdir(ep.path):
            with open(os.path.join(ep.path, METADATA_FILE), "w", encoding="utf-8") as f:
                json.dump(meta, f, ensure_ascii=False, indent=2)
        return ep, meta

    def close_if_recording(self):
        """종료(Ctrl-C) 때 기록 중이면 실패로 닫아 파일이 깨지지 않게 한다."""
        if self.episode:
            ep, _ = self._close(StopEpisode.Request.FAILURE, "recorder 종료로 중단됨")
            self.get_logger().warn(f"기록 중 종료되어 실패로 닫음: {ep.id}")


def main():
    rclpy.init()
    node = Recorder()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.close_if_recording()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
