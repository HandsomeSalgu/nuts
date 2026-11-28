package com.a201.backend.robot;

/**
 * 손목 영상 화소 → 점의 로봇 답 (원격 조작 규격 4.6, API 8.6). 로봇이 보낸 값을 그대로 옮긴다.
 * HTTP 응답에서는 필드 이름이 그대로(한 단어) 나가고 값이 없으면 null 이다.
 *
 * @param ok          점을 찾았는지
 * @param reason      못 찾은 까닭 (NOT_READY, NO_DEPTH, NOT_FLAT 등). 찾았으면 빈 문자열
 * @param point       누른 점 [m], 팔 받침 기준. 못 찾으면 null
 * @param distance    카메라에서 점까지 광축 방향 거리 [m]. 모르면 null
 * @param reachable   그 점으로 갈 수 있는지
 * @param unreachable 못 가는 까닭 (TCP_MIN_Z, JOINT_RANGE 등)
 * @param goal        목표 TCP 위치 [m]. 정하지 못하면 null
 */
public record TeleopLocateResult(Boolean ok, String reason, Point point, Double distance, Boolean reachable,
		String unreachable, Point goal) {

	/** [m], 팔 받침(arm_base_link) 기준 */
	public record Point(Double x, Double y, Double z) {

	}

}
