package com.a201.backend.task;

import java.util.Set;

/** 서버가 보낸 지시의 상태 (ERD 3.4 task_order.status). */
public enum OrderStatus {

	/** 보냈고 로봇의 수락·거절을 기다린다 */
	SENT,
	ACCEPTED,
	REJECTED,
	/** 정한 시간 안에 수락·거절이 없었다 (통신 규격 6.1). 늦게 수락되면 ACCEPTED 로 고친다 */
	NO_RESPONSE,
	COMPLETED,
	FAILED,
	CANCELLED,
	/**
	 * 수락한 지시가 로봇 state 에 없어(로봇 재시작 등) 재개·종료할 때 끝낸 지시 (통신 규격 6.4, API 4.6).
	 * 로봇에 없는 것을 보고 정했으므로 늦은 보고로 고치지 않는다
	 */
	LOST;

	/** 로봇이 실행 중이거나 곧 실행할 수 있는 지시 */
	public static final Set<OrderStatus> ALIVE = Set.of(SENT, ACCEPTED);

}
