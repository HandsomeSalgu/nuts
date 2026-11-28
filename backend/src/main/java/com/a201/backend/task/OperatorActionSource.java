package com.a201.backend.task;

/** 누가 보낸 조작인지 (ERD 5.4 operator_action.source) */
public enum OperatorActionSource {

	/** 운영자가 요청했다 (API 4.5~4.7) */
	OPERATOR,
	/** 멈춘 작업인데 로봇이 움직여 서버가 pause 를 보냈다 (API 4.5, 통신 규격 6.4). 사람 개입이 아니다 */
	SERVER

}
