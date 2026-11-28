package com.a201.backend.metrics;

import com.a201.backend.task.StepType;

/** 검증 지표의 단계 묶음. 이동·교체·작업별 성공률과 시간을 낸다 (NFR-01, -154). 점검·재확인은 따로 둔다. */
public enum StepGroup {

	MOVE("이동"),
	CHANGE("교체"),
	WORK("작업"),
	CHECK("점검");

	private final String label;

	StepGroup(String label) {
		this.label = label;
	}

	public String label() {
		return label;
	}

	public static StepGroup of(StepType step) {
		return switch (step) {
			case NAVIGATE, DOCK, UNDOCK -> MOVE;
			case CHANGE_BIT -> CHANGE;
			case FASTEN -> WORK;
			case CHECK_BOLT -> CHECK;
		};
	}

}
