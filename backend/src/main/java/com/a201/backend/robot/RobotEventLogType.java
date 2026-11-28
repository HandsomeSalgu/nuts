package com.a201.backend.robot;

/**
 * 로봇 연결·정지·고장 기록의 종류 (ERD 5.2 robot_event.type, API 8.3).
 * LINK_LOST 는 통신 단절 기준(R-2) 답 뒤에, 비상정지(ESTOP_*)는 R-1 에서 다시 두면 더한다.
 */
public enum RobotEventLogType {

	/** 로봇 connection 이 ONLINE */
	CONNECTED,
	/** 로봇 connection 이 OFFLINE 이거나 CONNECTIONBROKEN(Last Will) */
	DISCONNECTED,
	/** 로봇 event STOP_ENTERED */
	STOP_ENTERED,
	/** 로봇 event STOP_CLEARED */
	STOP_CLEARED,
	/** 로봇 event FAULT */
	FAULT

}
