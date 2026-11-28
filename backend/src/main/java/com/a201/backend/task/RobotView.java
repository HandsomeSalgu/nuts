package com.a201.backend.task;

import java.util.Set;

/**
 * 재개·종료를 정할 때 보는 로봇의 지금 모습 (통신 규격 6.4, API 4.6·4.7).
 * 연결 상태와 state 는 MQTT 연동(robot 패키지)이 서버 메모리에 들고 있고, 작업은 이 값만 받는다.
 * orderState 값을 나누는 곳도 여기 한 곳이다 ({@link #isMoving}, {@link #isFinished}).
 *
 * @param connected  서버가 마지막으로 받은 로봇 connection 이 ONLINE 인지
 * @param stateKnown 서버가 로봇 state 를 받았고, 로봇이 다시 연결된 뒤에도 새 state 를 받았는지
 * @param orderId    state 의 orderId: 로봇이 마지막으로 수락한 지시. 없으면 null
 * @param orderState state 의 orderState. 로봇이 값을 늘릴 수 있어 문자열로 둔다. 없으면 null
 */
public record RobotView(boolean connected, boolean stateKnown, String orderId, String orderState) {

	/** 로봇이 지시를 실행하고 있는 orderState (통신 규격 5.4) */
	private static final Set<String> MOVING = Set.of("ACCEPTED", "RUNNING");

	/** 로봇이 그 지시를 끝냈다고 알리는 orderState (통신 규격 5.4) */
	private static final Set<String> FINISHED = Set.of("COMPLETED", "FAILED", "CANCELLED");

	/** 서버가 연결 상태도 state 도 받은 적 없는 로봇 */
	public static final RobotView UNKNOWN = new RobotView(false, false, null, null);

	/** state 를 지금 로봇의 모습으로 믿을 수 있는지: 연결되어 있고 state 를 받았다 */
	boolean reliable() {
		return connected && stateKnown;
	}

	/** state 에 그 지시가 보이는지 */
	boolean shows(String orderId) {
		return orderId.equals(this.orderId);
	}

	/** state 의 지시를 로봇이 끝냈다고 알렸는지 */
	boolean orderFinished() {
		return isFinished(orderState);
	}

	/** 로봇이 지시를 실행하고 있는 orderState 인지 (ACCEPTED, RUNNING). null 이면 false */
	public static boolean isMoving(String orderState) {
		// Set.of 는 null 을 찾으면 NullPointerException 을 낸다
		return orderState != null && MOVING.contains(orderState);
	}

	/** 로봇이 지시를 끝냈다는 orderState 인지 (COMPLETED, FAILED, CANCELLED). null 이면 false */
	public static boolean isFinished(String orderState) {
		return orderState != null && FINISHED.contains(orderState);
	}

}
