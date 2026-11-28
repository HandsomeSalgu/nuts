package com.a201.backend.task.api;

import com.a201.backend.task.TaskReview;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/**
 * 사람 결과 확인 요청 (API 4.8, FR-19).
 *
 * @param passed 사람이 실물·진동을 다시 보고 내린 판정
 * @param note   메모. 생략할 수 있다. 사람이 쓴 값이라 자르지 않고 길면 400 이다
 */
public record ReviewTaskRequest(
		@NotNull Boolean passed,
		@Size(max = TaskReview.NOTE_MAX_LENGTH) String note) {

}
