package com.a201.backend.task;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.EnumSet;
import java.util.Map;
import java.util.Set;

import org.junit.jupiter.api.Test;

/** 상태 전이 표가 Docs/spec/task-state.md 와 같은지 모든 쌍을 확인한다. */
class TaskStatusTest {

	private static final Map<TaskStatus, Set<TaskStatus>> ALLOWED = Map.of(
			TaskStatus.PENDING, EnumSet.of(TaskStatus.RUNNING, TaskStatus.ABORTED),
			TaskStatus.RUNNING, EnumSet.of(TaskStatus.HALTED, TaskStatus.COMPLETED, TaskStatus.DISMISSED,
					TaskStatus.ESCALATED),
			// 종료는 ABORTED, 복귀만 남았으면 판정대로 (task-state.md 9장 9번)
			TaskStatus.HALTED, EnumSet.of(TaskStatus.RUNNING, TaskStatus.ABORTED, TaskStatus.COMPLETED,
					TaskStatus.DISMISSED, TaskStatus.ESCALATED),
			TaskStatus.COMPLETED, EnumSet.noneOf(TaskStatus.class),
			TaskStatus.ABORTED, EnumSet.noneOf(TaskStatus.class),
			TaskStatus.DISMISSED, EnumSet.noneOf(TaskStatus.class),
			TaskStatus.ESCALATED, EnumSet.noneOf(TaskStatus.class));

	@Test
	void onlyListedTransitionsAreAllowed() {
		for (TaskStatus from : TaskStatus.values()) {
			for (TaskStatus to : TaskStatus.values()) {
				assertThat(from.canTransitionTo(to)).as(from + " -> " + to).isEqualTo(ALLOWED.get(from).contains(to));
			}
		}
	}

	@Test
	void terminalStatesHaveNoExit() {
		for (TaskStatus status : TaskStatus.values()) {
			assertThat(status.isTerminal()).as(status.name()).isEqualTo(ALLOWED.get(status).isEmpty());
		}
	}

}
