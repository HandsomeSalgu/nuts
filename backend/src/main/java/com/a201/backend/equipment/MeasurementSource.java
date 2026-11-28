package com.a201.backend.equipment;

/** 데이터 출처 (NFR-04, API 6.4·7.1 source). 게이트웨이 제안(-127) 값이다 (A-7) */
public enum MeasurementSource {

	/** 실측 */
	REAL,
	/** 모의 설비 */
	MOCK,
	/** 시뮬레이션 */
	SIM

}
