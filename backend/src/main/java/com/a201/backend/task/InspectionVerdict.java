package com.a201.backend.task;

/** 점검 지시 뒤 서버 판정 (개정 E 판단2, task-state.md 4장). 복귀 뒤 종료 상태를 정한다. */
public enum InspectionVerdict {

	/** 풀린 볼트가 있다. 정비한다 → COMPLETED */
	LOOSE(TaskStatus.COMPLETED),
	/** 이상 없음, 오경보 (FR-03) → DISMISSED */
	NO_ISSUE(TaskStatus.DISMISSED),
	/** 판정할 수 없다. 점검 요청 (FR-04) → ESCALATED */
	UNDETERMINED(TaskStatus.ESCALATED);

	private final TaskStatus terminal;

	InspectionVerdict(TaskStatus terminal) {
		this.terminal = terminal;
	}

	/** 복귀 지시가 끝난 뒤 작업이 들어갈 종료 상태 */
	TaskStatus terminal() {
		return terminal;
	}

}
