package com.a201.backend.task;

import java.util.Objects;

/**
 * 로봇이 보고한 지시 결과 (통신 규격 4.3 ORDER_FINISHED). 작업의 다음 판단은 이 보고로 한다.
 * 실패인데 실패 코드가 없으면 INTERNAL_ERROR 로 받는다 (task-state.md 6장).
 *
 * @param failedStepSeq 실패한 단계의 지시 안 순번. 실패가 아니면 null
 */
public record OrderReport(OrderResult result, Integer failedStepSeq, FailureCode failureCode) {

	public OrderReport {
		Objects.requireNonNull(result, "result");
		if (result != OrderResult.FAILED) {
			failureCode = null;
		}
		else if (failureCode == null) {
			failureCode = FailureCode.INTERNAL_ERROR;
		}
	}

}
