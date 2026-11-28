package com.a201.backend.metrics.api;

import com.a201.backend.metrics.Intervention;
import com.a201.backend.metrics.InterventionPhase;
import com.a201.backend.metrics.InterventionType;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/**
 * 서버 밖 개입 기록 요청 (API 4.9).
 *
 * @param stepSeq 단계 번호. phase 가 STEP 일 때만 넣는다
 * @param note    메모. 생략할 수 있다. 사람이 쓴 값이라 자르지 않고 길면 400 이다
 */
record InterventionRequest(
		@NotNull InterventionPhase phase,
		Integer stepSeq,
		@NotNull InterventionType type,
		@Size(max = Intervention.NOTE_MAX_LENGTH) String note) {

}
