package com.a201.backend.robot;

import java.util.Map;

/**
 * 원격 조작 화면이 보낸 명령 하나 (API 10.4 teleop.command, 원격 조작 규격 4.2). 쓰지 않는 칸은 비어 있어도 된다.
 * 값 확인과 seq·ts 붙이기는 {@link TeleopSessions#command} 가 한다.
 *
 * @param space   JOINT, TCP, POINT
 * @param joint   관절 이름 → 속도 비율 -1~1 (JOINT). 빠진 관절은 0
 * @param tcp     x, y, z, pitch → 속도 비율 -1~1 (TCP). 빠진 축은 0
 * @param point   x, y, z [m], 팔 받침 기준 (POINT)
 * @param speed   다가가는 빠르기 비율 0~1 (POINT)
 * @param spindle 주축 조그 -1, 0, 1. 비우면 0
 */
public record TeleopCommand(String sessionId, String space, Map<String, Double> joint, Map<String, Double> tcp,
		Map<String, Double> point, Double speed, Integer spindle) {

}
