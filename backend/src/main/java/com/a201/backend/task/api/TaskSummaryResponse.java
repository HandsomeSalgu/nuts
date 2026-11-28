package com.a201.backend.task.api;

import static com.a201.backend.task.api.TaskResponse.kst;

import java.time.OffsetDateTime;

import com.a201.backend.task.FailureCode;
import com.a201.backend.task.InspectionVerdict;
import com.a201.backend.task.ServerStage;
import com.a201.backend.task.StepType;
import com.a201.backend.task.Task;
import com.a201.backend.task.TaskStatus;

/**
 * 작업 목록 항목 (API 4.3). 작업 상세(4.2)에서 bolts·orders·steps 를 빼고 current_step 을 더했다.
 * 승인 단계(approval_required, server_stage, approval)와 결과 확인·점검 처리(review, inspection)는 상세와 같다.
 *
 * @param orderResultOverdue 로봇은 마지막 지시를 끝냈다고 알렸는데 끝 보고가 10초 넘게 오지 않았는지. 상세(4.2)와 같다
 * @param currentStep 진행 중인 단계. 아직 성공하지 않은 첫 단계이고, 모두 성공했으면 null. 승인을 기다리는 동안에도 null 이다
 */
public record TaskSummaryResponse(
		long id,
		String robotId,
		String equipmentId,
		Long anomalyEventId,
		TaskStatus status,
		StepType currentStep,
		InspectionVerdict inspectionVerdict,
		FailureCode haltReason,
		boolean orderResultOverdue,
		OffsetDateTime createdAt,
		OffsetDateTime startedAt,
		OffsetDateTime finishedAt,
		boolean approvalRequired,
		ServerStage serverStage,
		OffsetDateTime serverStageStartedAt,
		TaskResponse.Approval approval,
		TaskResponse.Review review,
		TaskResponse.Inspection inspection) {

	public static TaskSummaryResponse from(Task task) {
		return new TaskSummaryResponse(task.getId(), task.getRobotId(), task.getEquipmentId(),
				task.getAnomalyEventId(), task.getStatus(), task.getCurrentStepType(), task.getInspectionVerdict(),
				task.getHaltReason(), task.isOrderResultOverdue(), kst(task.getCreatedAt()), kst(task.getStartedAt()),
				kst(task.getFinishedAt()),
				task.isApprovalRequired(), task.getServerStage(), kst(task.getServerStageStartedAt()),
				TaskResponse.Approval.of(task), TaskResponse.Review.of(task), TaskResponse.Inspection.of(task));
	}

}
