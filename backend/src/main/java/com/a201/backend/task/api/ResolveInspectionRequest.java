package com.a201.backend.task.api;

import com.a201.backend.task.InspectionResolution;

import jakarta.validation.constraints.Size;

/**
 * 점검 요청 처리 요청 (API 5.2, FR-04).
 *
 * @param note 처리 내용. 생략할 수 있다. 사람이 쓴 값이라 자르지 않고 길면 400 이다
 */
public record ResolveInspectionRequest(
		@Size(max = InspectionResolution.NOTE_MAX_LENGTH) String note) {

}
