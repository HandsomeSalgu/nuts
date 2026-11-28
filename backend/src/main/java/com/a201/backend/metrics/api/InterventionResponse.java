package com.a201.backend.metrics.api;

import static com.a201.backend.task.api.TaskResponse.kst;
import static com.a201.backend.task.api.TaskResponse.username;

import java.time.OffsetDateTime;

import com.a201.backend.metrics.Intervention;
import com.a201.backend.metrics.InterventionPhase;
import com.a201.backend.metrics.InterventionType;

/**
 * 서버 밖 개입 기록 (API 4.9). recorded_at 은 기록을 남긴 시각이다.
 *
 * @param recordedBy 기록을 남긴 운영자의 gitlab_username. V12 전에 남긴 기록이면 null
 */
record InterventionResponse(long id, long taskId, InterventionPhase phase, Integer stepSeq, InterventionType type,
		String note, OffsetDateTime recordedAt, String recordedBy) {

	static InterventionResponse from(Intervention intervention) {
		return new InterventionResponse(intervention.getId(), intervention.getTaskId(), intervention.getPhase(),
				intervention.getStepSeq(), intervention.getType(), intervention.getNote(),
				kst(intervention.getRecordedAt()), username(intervention.getRecordedBy()));
	}

}
