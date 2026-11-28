package com.a201.backend.task;

import java.time.Instant;
import java.util.Objects;

/**
 * 로봇이 보고한 단계 결과 (통신 규격 4.3 STEP_FINISHED).
 * 실패인데 실패 코드가 없으면 버리지 않고 INTERNAL_ERROR 로 받는다. 버리면 작업이 멈추지 않는다 (task-state.md 6장).
 *
 * @param stepSeq 지시 안의 단계 순번 (1부터)
 * @param bitId   로봇이 보고한 사용 비트 (FR-20)
 */
public record StepReport(
		int stepSeq,
		StepType action,
		StepOutcome result,
		Integer retries,
		FailureCode failureCode,
		String detail,
		Instant startedAt,
		Instant finishedAt,
		String bitId) {

	public StepReport {
		Objects.requireNonNull(action, "action");
		Objects.requireNonNull(result, "result");
		if (stepSeq < 1) {
			throw new IllegalArgumentException("stepSeq 는 1 이상이어야 한다: " + stepSeq);
		}
		if (result == StepOutcome.SUCCEEDED) {
			failureCode = null;
		}
		else if (failureCode == null) {
			failureCode = FailureCode.INTERNAL_ERROR;
		}
	}

}
