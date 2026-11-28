package com.a201.backend.robot;

import java.util.List;

/**
 * 로봇이 보낸 마지막 {@code state} (통신 규격 4.2). 서버가 읽는 필드만 둔다. 로봇이 더 보낸 필드는 무시한다.
 * 값 목록(mode, orderState)은 로봇이 늘릴 수 있어 문자열로 둔다.
 *
 * @param orderId       마지막으로 수락한 지시. 끝난 뒤에도 다음 지시를 수락할 때까지 남는다
 * @param rejectedOrder 마지막으로 거절한 지시. 거절해도 orderId 는 바뀌지 않는다
 * @param ts            로봇이 보낸 시각 (UTC epoch ms)
 * @param teleop        원격 조작 중이면 그 세션 (원격 조작 규격 4.3). 아니면 null
 */
public record RobotState(
		String robotId,
		Long ts,
		String mode,
		String orderId,
		String orderState,
		RejectedOrder rejectedOrder,
		Integer stepSeq,
		String stepAction,
		Pose pose,
		String bitId,
		List<Battery> battery,
		List<RobotError> errors,
		List<ActionState> actionStates,
		Teleop teleop) {

	/** 새 지시를 받을 수 있는 모드 (통신 규격 5.3) */
	static final String IDLE = "IDLE";

	public record RejectedOrder(String orderId, String reason) {

	}

	/** map 좌표 (m, rad) */
	public record Pose(Double x, Double y, Double theta) {

	}

	public record Battery(String pack, Double percent) {

	}

	/** @param level WARNING, FATAL */
	public record RobotError(String code, String level, String message) {

	}

	/**
	 * 즉시 명령의 처리 상태 (통신 규격 4.5). 결과 확인은 중단·재개·종료가 쓴다.
	 *
	 * @param status RUNNING, FINISHED, FAILED
	 */
	public record ActionState(String actionId, String actionType, String status, String reason) {

	}

	/**
	 * 원격 조작 상태 (원격 조작 규격 4.3).
	 *
	 * @param holding 명령이 T_hold 넘게 끊겨 멈춰 있음
	 * @param armed   0 명령을 받아 움직일 수 있음 (재무장)
	 * @param limited 범위 끝·작업 공간 한계에 걸린 관절과 한계 이름
	 * @param reached 터치 이동(POINT)이 목표에 닿음
	 */
	public record Teleop(String sessionId, Long lastSeq, Boolean holding, Boolean armed, List<String> limited,
			Boolean reached) {

	}

}
