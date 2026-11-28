"""mm_teleop 테스트가 같이 쓰는 실물 팔 URDF 조각 (ROS 없이). test_teleop_ik, test_teleop_point,
test_touch_locate 가 불러온다."""

# 실물 URDF (robot_description robot.urdf.xacro, ee:=so101_toolchanger) 의 팔 받침 → TCP 사슬.
# 11/10 xacro 출력에서 그대로 옮겼다. ros2_control 의 <joint> 는 무시되는지 보려고 넣었다.
JOINT = (
    '<joint name="{}" type="{}"><parent link="{}"/><child link="{}"/>{}<axis xyz="0 0 1"/></joint>'
)
ARM = [
    ("shoulder_pan", "revolute", "arm_base_link", "shoulder_link",
     "0.0388353 -8.97657e-09 0.0624", "3.14159 4.18253e-17 -3.14159"),
    ("shoulder_lift", "revolute", "shoulder_link", "upper_arm_link",
     "-0.0303992 -0.0182778 -0.0542", "-1.5708 -1.5708 0"),
    ("elbow_flex", "revolute", "upper_arm_link", "lower_arm_link",
     "-0.11257 -0.028 1.73763e-16", "-3.63608e-16 8.74301e-16 1.5708"),
    ("wrist_flex", "revolute", "lower_arm_link", "wrist_link",
     "-0.1349 0.0052 3.62355e-17", "4.02456e-15 8.67362e-16 -1.5708"),
    ("wrist_roll", "revolute", "wrist_link", "gripper_link",
     "5.55112e-17 -0.0611 0.0181", "1.5708 0.0486795 3.14159"),
    ("ee_mount_joint", "fixed", "gripper_link", "ee_mount_link", "0 0 0", "0 0 0"),
    ("so101_gripper_mount_joint", "fixed", "ee_mount_link", "so101_gripper_link", "0 0 0", "0 0 0"),
    ("gripper_frame_joint", "fixed", "so101_gripper_link", "gripper_frame_link",
     "0 0 -0.1176", "0 3.141592653589793 0"),
]  # fmt: skip


def urdf(arm=ARM):
    joints = "".join(
        JOINT.format(name, kind, parent, child, f'<origin xyz="{xyz}" rpy="{rpy}"/>')
        for name, kind, parent, child, xyz, rpy in arm
    )
    mount = JOINT.format("arm_mount_joint", "fixed", "deck_link", "arm_base_link", "")
    control = '<ros2_control name="x"><joint name="elbow_flex"/></ros2_control>'
    return f'<robot name="r">{mount}{joints}{control}</robot>'
