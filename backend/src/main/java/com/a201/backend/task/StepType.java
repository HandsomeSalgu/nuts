package com.a201.backend.task;

/** 작업 단계 (통신 규격 5.2, FR-07). 단계 구성은 지시 종류({@link OrderType})마다 다르다. */
public enum StepType {

	NAVIGATE,
	DOCK,
	CHECK_BOLT,
	CHANGE_BIT,
	FASTEN,
	UNDOCK

}
