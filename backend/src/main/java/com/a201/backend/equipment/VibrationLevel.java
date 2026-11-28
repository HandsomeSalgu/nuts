package com.a201.backend.equipment;

/**
 * 진동 판정 단계 (API 6.4 level, 7.1 level). 게이트웨이가 정한다. 게이트웨이 제안(-127) 값이다 (A-4).
 * 선언 순서가 심한 정도 순서다.
 */
public enum VibrationLevel {

	/** 점수가 임계값 미만 */
	NORMAL,
	/** 임계값 이상이지만 아직 연속 3번이 안 됨 */
	WARNING,
	/** 연속 3번 이상. 이상 상태 */
	CRITICAL

}
