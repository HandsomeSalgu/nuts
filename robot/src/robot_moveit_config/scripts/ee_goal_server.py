#!/usr/bin/env python3
"""엔드이펙터 목표 → IK → 팔 이동 액션 서버.

외부에서는 TCP(gripper_frame_link) 목표 위치와 접근 방향만 보낸다. 관절값은 여기서 구한다.

  /move_end_effector (mm_interfaces/action/MoveEndEffector)
  목표 검증 → IK(reach_check.solve, 위치 + 접근 방향) → 충돌 판정 → MoveIt 계획·실행
  → /joint_states 로 실제 도달 오차 확인

MoveIt(move_group)이 떠 있는 상태에서 실행한다 (demo.launch.py, moveit_gazebo, moveit_isaac 공통).
  ros2 run robot_moveit_config ee_goal_server.py
  ros2 run robot_moveit_config ee_goal.py 0.25 0 0.15 --approach 1 0 0

- 장애물은 MoveIt planning scene 에 들어 있는 것만 본다 (지금은 로봇 자신).
  설비 충돌은 아직 넣지 않았다.
- 취소는 실행 전 단계(IK·충돌 판정)까지만 받는다. 움직이는 중 정지는 정지 로직이라 사람이 정한다.
"""

import math
import threading
import time

import numpy as np
import rclpy
import tf2_ros
from mm_interfaces.action import MoveEndEffector
from moveit_msgs.action import MoveGroup
from moveit_msgs.msg import Constraints, JointConstraint, MotionPlanRequest, MoveItErrorCodes
from rclpy.action import ActionServer, CancelResponse, GoalResponse
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.duration import Duration
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.time import Time
from reach_check import ARM_JOINTS, FRAME, ArmFK, Checker, solve
from scipy.spatial.transform import Rotation
from sensor_msgs.msg import JointState

Result = MoveEndEffector.Result
DEFAULT_POS_TOL = 0.002  # [m]
DEFAULT_ANG_TOL = math.radians(10)  # 10/28 결정한 접근 방향 허용 오차
DEFAULT_SCALING = 0.3
SETTLE = 0.5  # [s] 실행 뒤 관절이 멈출 때까지 기다린 다음 오차를 잰다
PLAN_TRIES = 3  # OMPL 은 무작위라 같은 목표도 가끔 실패한다
# 계획이 아니라 실행 단계에서 난 MoveIt 오류
EXECUTION_ERRORS = {
    MoveItErrorCodes.CONTROL_FAILED,
    MoveItErrorCodes.UNABLE_TO_AQUIRE_SENSOR_DATA,
    MoveItErrorCodes.TIMED_OUT,
    MoveItErrorCodes.PREEMPTED,
}


class EeGoalServer(Node):
    def __init__(self, checker: Checker, arm: ArmFK):
        super().__init__("ee_goal_server")
        self.checker = checker  # MoveIt 서비스·액션 클라이언트. 액션 콜백 스레드에서만 돌린다
        self.arm = arm
        self.rng = np.random.default_rng(0)
        self.busy = threading.Lock()
        self.executing = False
        self.joints = {}
        self.tf_buffer = tf2_ros.Buffer()
        self.tf_listener = tf2_ros.TransformListener(self.tf_buffer, self)
        group = ReentrantCallbackGroup()
        self.create_subscription(JointState, "/joint_states", self._on_joints, 10)
        ActionServer(
            self,
            MoveEndEffector,
            "move_end_effector",
            execute_callback=self._execute,
            goal_callback=self._on_goal,
            cancel_callback=self._on_cancel,
            callback_group=group,
        )

    def _on_joints(self, msg):
        self.joints.update(zip(msg.name, msg.position, strict=False))

    def _on_goal(self, _goal):
        # 팔은 하나라 한 번에 목표 하나만 받는다
        return GoalResponse.REJECT if self.busy.locked() else GoalResponse.ACCEPT

    def _on_cancel(self, _handle):
        return CancelResponse.REJECT if self.executing else CancelResponse.ACCEPT

    def _execute(self, handle):
        with self.busy:
            try:
                return self._run(handle)
            finally:
                self.executing = False

    def _finish(self, handle, code, reason, q=None, pos=math.nan, ang=math.nan):
        result = Result(code=code, reason=reason, position_error=pos, angle_error=ang)
        if q is not None:
            result.joint_names = list(ARM_JOINTS)
            result.joint_positions = [float(v) for v in q]
        if code == Result.SUCCESS:
            handle.succeed()
        elif code == Result.CANCELED:
            handle.canceled()
        else:
            handle.abort()
        self.get_logger().info(f"code {code}: {reason}")
        return result

    def _feedback(self, handle, stage, progress):
        handle.publish_feedback(MoveEndEffector.Feedback(stage=stage, progress=progress))

    def _run(self, handle):
        goal = handle.request
        pos_tol = goal.position_tolerance or DEFAULT_POS_TOL
        ang_tol = goal.angle_tolerance or DEFAULT_ANG_TOL
        scaling = goal.velocity_scaling or DEFAULT_SCALING
        if not (0 < pos_tol and 0 < ang_tol <= math.pi and 0 < scaling <= 1):
            return self._finish(handle, Result.INVALID_GOAL, "허용 오차·속도 배율 범위 밖")
        try:
            target, approach = self._to_base(goal)
        except (tf2_ros.TransformException, ValueError) as exc:
            return self._finish(handle, Result.INVALID_GOAL, str(exc))

        # 1) IK: 허용 오차 안의 해를 충돌 없는 것부터 고른다
        self._feedback(handle, "ik", 0.1)
        sols = solve(self.arm, target, approach, self.rng, pos_tol)
        within = [s for s in sols if s[1] <= pos_tol and math.radians(s[2]) <= ang_tol]
        if not within:
            q, pos, ang = sols[0]
            return self._finish(
                handle,
                Result.UNREACHABLE,
                f"허용 오차 안의 해 없음 (가장 가까운 해: 위치 {pos * 1000:.1f} mm,"
                f" 방향 {ang:.1f}°)",
                q,
                pos,
                math.radians(ang),
            )
        chosen, contacts = None, []
        for q, pos, ang in within:
            hits = self.checker.contacts(q)
            if not hits:
                chosen = (q, pos, ang)
                break
            contacts = hits
        if chosen is None:
            q, pos, ang = within[0]
            pairs = ", ".join("-".join(c) for c in contacts[:3])
            return self._finish(
                handle, Result.IN_COLLISION, f"해가 모두 충돌 ({pairs})", q, pos, math.radians(ang)
            )
        if handle.is_cancel_requested:
            return self._finish(handle, Result.CANCELED, "실행 전에 취소", chosen[0])

        # 2) 계획·실행 (이 단계부터는 취소를 받지 않는다)
        q = chosen[0]
        self.executing = True
        self._feedback(handle, "plan_execute", 0.3)
        err = MoveItErrorCodes.FAILURE
        for _ in range(PLAN_TRIES):
            err = self._move(q, scaling)
            if err == MoveItErrorCodes.SUCCESS or err in EXECUTION_ERRORS:
                break
        if err in EXECUTION_ERRORS:
            return self._finish(handle, Result.EXECUTION_FAILED, f"MoveIt 실행 오류 {err}", q)
        if err != MoveItErrorCodes.SUCCESS:
            return self._finish(handle, Result.PLAN_FAILED, f"MoveIt 계획 오류 {err}", q)

        # 3) 실제 관절값으로 도달 오차를 잰다
        self._feedback(handle, "verify", 0.9)
        time.sleep(SETTLE)
        actual = np.array([self.joints.get(n, math.nan) for n in ARM_JOINTS])
        m = self.arm.tcp(actual)
        pos = float(np.linalg.norm(m[:3, 3] - target))
        ang = math.acos(float(np.clip(m[:3, 2] @ approach, -1.0, 1.0)))
        if pos > pos_tol or ang > ang_tol:
            return self._finish(
                handle,
                Result.EXECUTION_FAILED,
                f"실행 뒤 허용 오차 밖 (위치 {pos * 1000:.1f} mm, 방향 {math.degrees(ang):.1f}°)",
                q,
                pos,
                ang,
            )
        return self._finish(
            handle,
            Result.SUCCESS,
            f"도달 (위치 {pos * 1000:.1f} mm, 방향 {math.degrees(ang):.1f}°)",
            q,
            pos,
            ang,
        )

    def _to_base(self, goal):
        """목표 위치·접근 방향을 base_footprint 기준으로 바꾼다."""
        approach = np.array([goal.approach.x, goal.approach.y, goal.approach.z])
        norm = np.linalg.norm(approach)
        if norm < 1e-9:
            raise ValueError("접근 방향이 0 벡터")
        approach /= norm
        point = np.array([goal.target.point.x, goal.target.point.y, goal.target.point.z])
        frame = goal.target.header.frame_id or FRAME
        if frame != FRAME:
            tf = self.tf_buffer.lookup_transform(
                FRAME, frame, Time(), timeout=Duration(seconds=1.0)
            ).transform
            r = Rotation.from_quat([tf.rotation.x, tf.rotation.y, tf.rotation.z, tf.rotation.w])
            point = r.apply(point) + [tf.translation.x, tf.translation.y, tf.translation.z]
            approach = r.apply(approach)
        return point, approach

    def _move(self, q, scaling):
        """관절 목표 q 로 계획 + 실행. MoveIt 오류 코드를 돌려준다."""
        req = MotionPlanRequest(
            group_name="arm", num_planning_attempts=2, allowed_planning_time=5.0
        )
        req.max_velocity_scaling_factor = scaling
        req.max_acceleration_scaling_factor = scaling
        req.goal_constraints.append(
            Constraints(
                joint_constraints=[
                    JointConstraint(
                        joint_name=n,
                        position=float(p),
                        tolerance_above=1e-3,
                        tolerance_below=1e-3,
                        weight=1.0,
                    )
                    for n, p in zip(ARM_JOINTS, q, strict=True)
                ]
            )
        )
        goal = MoveGroup.Goal(request=req)
        goal.planning_options.plan_only = False
        send = self.checker.move_group.send_goal_async(goal)
        rclpy.spin_until_future_complete(self.checker, send)
        handle = send.result()
        if not handle.accepted:
            return MoveItErrorCodes.FAILURE
        result = handle.get_result_async()
        rclpy.spin_until_future_complete(self.checker, result)
        return result.result().result.error_code.val


def main():
    rclpy.init()
    checker = Checker()
    checker.wait_ready()
    arm = ArmFK(checker.urdf)
    checker.check_fk(arm, np.random.default_rng(0))
    server = EeGoalServer(checker, arm)
    server.get_logger().info("move_end_effector 준비됨")
    executor = MultiThreadedExecutor()
    executor.add_node(server)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        server.destroy_node()
        checker.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
