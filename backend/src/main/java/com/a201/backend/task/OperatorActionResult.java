package com.a201.backend.task;

/** 운영자 조작의 로봇 응답 (ERD 5.4 operator_action.result). */
public enum OperatorActionResult {

	/** 로봇에 보냈고 응답을 기다린다 */
	PENDING,
	ACCEPTED,
	/** 로봇이 거부했다 (reject_reason) */
	REJECTED,
	/** 정한 시간 안에 응답이 없었다 (통신 규격 6.1). 늦게 응답하면 ACCEPTED·REJECTED 로 고친다 */
	NO_ACK,
	/** 로봇에 보낼 것이 없었다 (시작 전 작업 종료 등) */
	NOT_SENT

}
