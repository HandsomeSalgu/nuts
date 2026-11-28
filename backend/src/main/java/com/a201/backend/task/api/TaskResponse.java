package com.a201.backend.task.api;

import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Map;

import com.a201.backend.auth.AppUser;
import com.a201.backend.task.FailureCode;
import com.a201.backend.task.FastenResult;
import com.a201.backend.task.InspectionResolution;
import com.a201.backend.task.InspectionVerdict;
import com.a201.backend.task.OrderStatus;
import com.a201.backend.task.OrderType;
import com.a201.backend.task.RobotVerdict;
import com.a201.backend.task.ServerStage;
import com.a201.backend.task.StepOutcome;
import com.a201.backend.task.StepStatus;
import com.a201.backend.task.StepType;
import com.a201.backend.task.Task;
import com.a201.backend.task.TaskApproval;
import com.a201.backend.task.TaskBolt;
import com.a201.backend.task.TaskOrder;
import com.a201.backend.task.TaskReview;
import com.a201.backend.task.TaskStatus;
import com.a201.backend.task.TaskStep;
import com.a201.backend.task.TaskStepAttempt;
import com.a201.backend.task.TorqueMark;

/**
 * 작업 응답 (API 4.2). 값은 통신 규격과 같게 쓴다 (관제 화면도 같은 값을 쓴다).
 *
 * @param orderResultOverdue   로봇은 마지막 지시를 끝냈다고 알렸는데 끝 보고(ORDER_FINISHED)가 10초 넘게 오지 않았는지
 *                             (통신 규격 6.4). 끝 보고가 오거나 작업이 끝나면 false 다
 * @param approvalRequired     판정이 풀림이면 정비 지시 전에 운영자 승인을 거치는 작업인지
 * @param serverStage          진행 중인 서버 단계. 승인을 기다리면 APPROVAL, 없으면 null. 멈춘 작업(HALTED)에 남아 있으면
 *                             재개한 뒤 이어서 기다린다
 * @param serverStageStartedAt 그 서버 단계에 들어간 시각
 */
public record TaskResponse(
		long id,
		String robotId,
		String equipmentId,
		Long anomalyEventId,
		TaskStatus status,
		InspectionVerdict inspectionVerdict,
		FailureCode haltReason,
		boolean orderResultOverdue,
		OffsetDateTime createdAt,
		OffsetDateTime startedAt,
		OffsetDateTime finishedAt,
		boolean approvalRequired,
		ServerStage serverStage,
		OffsetDateTime serverStageStartedAt,
		Approval approval,
		Review review,
		Inspection inspection,
		List<Bolt> bolts,
		List<Order> orders,
		List<Step> steps) {

	private static final ZoneOffset KST = ZoneOffset.ofHours(9);

	/**
	 * 사람 결과 확인 (FR-19, API 4.2). COMPLETED 작업에서 확인했을 때만 있다.
	 *
	 * @param reviewedBy 확인한 운영자의 gitlab_username. V12 전에 남긴 확인이면 null
	 */
	public record Review(boolean passed, String note, String reviewedBy, OffsetDateTime reviewedAt) {

		static Review of(Task task) {
			TaskReview review = task.getReview();
			return review == null ? null
					: new Review(review.isPassed(), review.getNote(), username(review.getReviewedBy()),
							kst(review.getReviewedAt()));
		}

	}

	/**
	 * 점검 요청 처리 (FR-04, API 4.2). ESCALATED 작업에서만 있고, 처리 전이면 open 만 true 이고 나머지는 null 이다.
	 *
	 * @param resolvedBy 처리한 운영자의 gitlab_username. V12 전에 남긴 처리면 null
	 */
	public record Inspection(boolean open, String resolvedBy, OffsetDateTime resolvedAt, String note) {

		static Inspection of(Task task) {
			if (task.getStatus() != TaskStatus.ESCALATED) {
				return null;
			}
			InspectionResolution resolution = task.getInspectionResolution();
			return resolution == null ? new Inspection(true, null, null, null)
					: new Inspection(false, username(resolution.getResolvedBy()), kst(resolution.getResolvedAt()),
							resolution.getNote());
		}

	}

	/**
	 * 운영자의 정비 승인·거절 (API 4.2). 승인을 거치는 작업에서 승인·거절했을 때만 있다.
	 *
	 * @param approved  승인이면 true, 거절이면 false
	 * @param decidedBy 승인·거절한 운영자의 gitlab_username
	 */
	public record Approval(boolean approved, String note, String decidedBy, OffsetDateTime decidedAt) {

		static Approval of(Task task) {
			TaskApproval approval = task.getApproval();
			return approval == null ? null
					: new Approval(approval.isApproved(), approval.getNote(), username(approval.getDecidedBy()),
							kst(approval.getDecidedAt()));
		}

	}

	/** 작업에서 확인·체결한 볼트 (ERD 3.4 task_bolt) */
	public record Bolt(
			String boltId,
			boolean registered,
			String bitId,
			TorqueMark torqueMark,
			RobotVerdict robotVerdict,
			String evidenceUrl,
			OffsetDateTime inspectedAt,
			FastenResult fastenResult,
			Float revolutions,
			String stopReason,
			OffsetDateTime fastenedAt,
			RobotVerdict recheckVerdict) {

		static Bolt from(TaskBolt bolt) {
			return new Bolt(bolt.getBoltId(), bolt.isRegistered(), bolt.getBitId(), bolt.getTorqueMark(),
					bolt.getRobotVerdict(), bolt.getEvidenceUrl(), kst(bolt.getInspectedAt()), bolt.getFastenResult(),
					bolt.getRevolutions(), bolt.getStopReason(), kst(bolt.getFastenedAt()), bolt.getRecheckVerdict());
		}

	}

	/** 로봇에 보낸 지시 (ERD 3.4 task_order) */
	public record Order(
			String orderId,
			OrderType orderType,
			int firstStepSeq,
			int lastStepSeq,
			OrderStatus status,
			String rejectReason,
			FailureCode failureCode,
			OffsetDateTime sentAt,
			OffsetDateTime acceptedAt,
			OffsetDateTime finishedAt) {

		static Order from(TaskOrder order) {
			return new Order(order.getOrderId(), order.getOrderType(), order.getFirstStepSeq(),
					order.getLastStepSeq(), order.getStatus(), order.getRejectReason(), order.getFailureCode(),
					kst(order.getSentAt()), kst(order.getAcceptedAt()), kst(order.getFinishedAt()));
		}

	}

	/**
	 * @param params 로봇에 보낸 params 그대로라 키가 camelCase 다
	 */
	public record Step(int seq, StepType step, OrderType orderType, Map<String, Object> params, StepStatus status,
			int attempt, List<Attempt> attempts) {

		static Step from(TaskStep step) {
			return new Step(step.getSeq(), step.getStep(), step.getOrderType(), step.getParams(), step.getStatus(),
					step.getAttempt(), step.getAttempts().stream().map(Attempt::from).toList());
		}

	}

	/** 로봇이 단계를 한 번 실행한 기록 (FR-20, API 4.2). 로봇이 결과를 보고하기 전에는 결과 필드가 비어 있다. */
	public record Attempt(
			int attempt,
			String orderId,
			StepOutcome outcome,
			Integer retries,
			FailureCode failureCode,
			String detail,
			String bitId,
			FailureCode haltReason,
			OffsetDateTime startedAt,
			OffsetDateTime finishedAt,
			OffsetDateTime receivedAt,
			OffsetDateTime haltedAt) {

		static Attempt from(TaskStepAttempt attempt) {
			return new Attempt(attempt.getAttempt(), attempt.getOrderId(), attempt.getOutcome(), attempt.getRetries(),
					attempt.getFailureCode(), attempt.getDetail(), attempt.getBitId(), attempt.getHaltReason(),
					kst(attempt.getStartedAt()), kst(attempt.getFinishedAt()), kst(attempt.getReceivedAt()),
					kst(attempt.getHaltedAt()));
		}

	}

	public static TaskResponse from(Task task) {
		return new TaskResponse(task.getId(), task.getRobotId(), task.getEquipmentId(), task.getAnomalyEventId(),
				task.getStatus(), task.getInspectionVerdict(), task.getHaltReason(), task.isOrderResultOverdue(),
				kst(task.getCreatedAt()), kst(task.getStartedAt()), kst(task.getFinishedAt()),
				task.isApprovalRequired(), task.getServerStage(), kst(task.getServerStageStartedAt()),
				Approval.of(task), Review.of(task), Inspection.of(task),
				task.getBolts().stream().map(Bolt::from).toList(),
				task.getOrders().stream().map(Order::from).toList(),
				task.getSteps().stream().map(Step::from).toList());
	}

	/** 시각은 KST(+09:00)로 응답한다 (API 2.2). 관제 실시간 전송(control)도 쓴다. */
	public static OffsetDateTime kst(Instant time) {
		return time == null ? null : time.atOffset(KST);
	}

	/**
	 * 기록에 남은 운영자를 응답에 쓸 이름으로. 계정마다 하나인 gitlab_username 이고, 명세 예시 "operator1" 과 같다.
	 * GitLab 에서 이름을 바꾸면 로그인할 때 따라 바뀌므로 지난 기록도 지금 이름으로 보인다. 남기지 않았으면 null
	 */
	public static String username(AppUser user) {
		return user == null ? null : user.getGitlabUsername();
	}

}
