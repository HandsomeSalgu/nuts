package com.a201.backend.metrics;

/** 서버 밖 개입이 있었던 때 (ERD 3.6 task_intervention.phase). */
public enum InterventionPhase {

	/** 작업 시작 전 */
	BEFORE("작업 시작 전"),
	/** 단계 안. 단계 번호(task_step.seq)가 따로 있다 */
	STEP("단계"),
	/** 작업이 끝난 뒤 */
	AFTER("작업 끝난 뒤");

	private final String label;

	InterventionPhase(String label) {
		this.label = label;
	}

	/** 내려받는 표에 쓰는 이름 */
	public String label() {
		return label;
	}

}
