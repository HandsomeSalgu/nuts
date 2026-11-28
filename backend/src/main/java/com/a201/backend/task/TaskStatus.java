package com.a201.backend.task;

import java.util.Set;

/**
 * 작업 상태. 값은 통신 규격 5.5, 전이는 Docs/spec/task-state.md 를 따른다.
 * 허용되는 전이는 {@link #canTransitionTo} 한 곳에서만 정한다.
 */
public enum TaskStatus {

	PENDING,
	RUNNING,
	HALTED,
	COMPLETED,
	ABORTED,
	DISMISSED,
	ESCALATED;

	/** 끝나지 않은 상태. V2 마이그레이션의 task_unfinished_equipment_uk 조건과 같아야 한다. */
	public static final Set<TaskStatus> UNFINISHED = Set.of(PENDING, RUNNING, HALTED);

	/** 로봇이 맡고 있는 상태. V2 마이그레이션의 task_in_progress_robot_uk 조건과 같아야 한다. */
	public static final Set<TaskStatus> IN_PROGRESS = Set.of(RUNNING, HALTED);

	public boolean isTerminal() {
		return !UNFINISHED.contains(this);
	}

	public boolean canTransitionTo(TaskStatus next) {
		return switch (this) {
			case PENDING -> next == RUNNING || next == ABORTED;
			case RUNNING -> next == HALTED || next == COMPLETED || next == DISMISSED || next == ESCALATED;
			// 멈춘 작업을 종료하면 ABORTED 이고, 복귀만 남았으면 판정대로 끝난다 (task-state.md 9장 9번)
			case HALTED -> next == RUNNING || next == ABORTED || next == COMPLETED || next == DISMISSED
					|| next == ESCALATED;
			case COMPLETED, ABORTED, DISMISSED, ESCALATED -> false;
		};
	}

}
