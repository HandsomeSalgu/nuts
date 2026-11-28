package com.a201.backend.robot;

/** 로봇 이벤트 종류 (통신 규격 4.3). V4 received_robot_event.type 의 CHECK 와 같다. */
public enum RobotEventType {

	STEP_STARTED,
	STEP_FINISHED,
	ORDER_FINISHED,
	INSPECTION_RESULT,
	BIT_CHANGE_RESULT,
	FASTEN_RESULT,
	FAULT,
	STOP_ENTERED,
	STOP_CLEARED

}
