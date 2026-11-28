package com.a201.backend.metrics;

/** 서버 밖 개입의 종류 (ERD 3.6 task_intervention.type). 목록은 측정 주관 답(-154, 2026-11-04)의 예를 따른다. */
public enum InterventionType {

	ROBOT_MOVED("로봇을 손으로 옮김"),
	TOOL_FITTED("비트·공구를 끼워 줌"),
	/** 전원·속도 등 */
	EQUIPMENT_OPERATED("설비를 손으로 조작함"),
	FASTENER_TOUCHED("너트·볼트를 손으로 만짐"),
	OTHER("기타");

	private final String label;

	InterventionType(String label) {
		this.label = label;
	}

	/** 내려받는 표에 쓰는 이름 */
	public String label() {
		return label;
	}

}
