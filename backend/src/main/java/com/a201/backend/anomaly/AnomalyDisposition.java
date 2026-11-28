package com.a201.backend.anomaly;

/** 이상 이벤트를 받았을 때 처리 결과 (API 7.1, ERD 4.4). 이벤트와 함께 저장하고 재전송에 그대로 돌려준다 */
public enum AnomalyDisposition {

	/** 작업을 만들었다 */
	TASK_CREATED,
	/** 그 설비에 끝나지 않은 작업이 있어 만들지 않았다 */
	EQUIPMENT_BUSY,
	/** 작업을 만들지 않는 단계다. 지금은 CRITICAL 에서만 만든다 (A-5, 게이트웨이 제안) */
	NO_TASK,
	/** 같은 이상 구간에서 이미 출동했다. 구간은 그 설비의 진동 요약이 모두 NORMAL 로 오면 끝난다 (E-3) */
	SUPPRESSED

}
