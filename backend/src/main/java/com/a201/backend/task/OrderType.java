package com.a201.backend.task;

/**
 * 로봇 지시 종류 (통신 규격 5.1). 작업 1건은 점검 → 정비(비트마다 1건) → 복귀 지시로 진행한다.
 */
public enum OrderType {

	/** NAVIGATE → DOCK → CHECK_BOLT */
	INSPECTION,
	/** CHANGE_BIT → NAVIGATE → DOCK → FASTEN → CHECK_BOLT */
	MAINTENANCE,
	/** UNDOCK → NAVIGATE(home) */
	RETURN

}
