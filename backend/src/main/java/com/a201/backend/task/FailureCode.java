package com.a201.backend.task;

/** 실패 코드 (통신 규격 5.8, FR-08). 로봇이 보고하는 코드는 RS 와 확정한다. */
public enum FailureCode {

	NAV_FAILED,
	DOCK_FAILED,
	UNDOCK_FAILED,
	BIT_CHANGE_FAILED,
	INSPECT_FAILED,
	FASTEN_FAILED,
	NG_EQUIPMENT_RUNNING,
	DEVICE_FAULT,
	INTERNAL_ERROR,
	/** 서버: 로봇이 지시를 거절했다 */
	ORDER_REJECTED,
	/** 서버: 정한 시간 안에 지시의 수락·거절이 없었다 */
	NO_RESPONSE,
	/** 서버: 정비 뒤 CHECK_BOLT 에서 OK 가 아닌 볼트가 있다 */
	BOLT_CHECK_FAILED,
	/** 서버: 운영자가 중단했다 */
	STOP_REQUESTED,
	/** 서버: 로봇과 통신이 끊겼다. 기준은 R-2 */
	LINK_LOST,
	/** 서버: 로봇이 STOP 모드에 들어갔다 (R-1) */
	ROBOT_STOP

}
