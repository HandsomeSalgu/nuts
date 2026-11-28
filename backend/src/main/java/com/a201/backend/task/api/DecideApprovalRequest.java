package com.a201.backend.task.api;

import com.a201.backend.task.TaskApproval;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/**
 * 정비 승인·거절 요청 (API 4.13).
 *
 * @param approved 승인이면 true, 거절이면 false
 * @param note     메모. 생략할 수 있다. 사람이 쓴 값이라 자르지 않고 길면 400 이다
 */
public record DecideApprovalRequest(
		@NotNull Boolean approved,
		@Size(max = TaskApproval.NOTE_MAX_LENGTH) String note) {

}
