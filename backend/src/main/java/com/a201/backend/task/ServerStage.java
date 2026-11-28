package com.a201.backend.task;

/**
 * 로봇 지시 사이에 서버가 직접 하는 단계 (아키텍처 개정 E 3-3, task-state.md 7장). 그동안 작업은 RUNNING 이고
 * 로봇에 살아 있는 지시가 없다. 값은 task.server_stage 의 CHECK(V13)와 같다.
 */
public enum ServerStage {

	/** 판정이 풀림이라 정비 지시를 보내기 전에 운영자 승인을 기다린다 */
	APPROVAL

}
