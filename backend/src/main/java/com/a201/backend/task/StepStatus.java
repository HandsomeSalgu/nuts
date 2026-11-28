package com.a201.backend.task;

/** 단계 상태. 가장 최근 시도를 따른다. */
public enum StepStatus {

	PENDING,
	RUNNING,
	SUCCEEDED,
	FAILED,
	/** 로봇의 결과 보고 없이 서버가 작업을 멈췄다 (중단 요청 등) */
	STOPPED

}
