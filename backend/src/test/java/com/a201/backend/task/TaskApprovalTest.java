package com.a201.backend.task;

import static com.a201.backend.task.TaskTest.completed;
import static com.a201.backend.task.TaskTest.failed;
import static com.a201.backend.task.TaskTest.inspected;
import static com.a201.backend.task.TaskTest.succeeded;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.time.Instant;
import java.util.List;

import org.junit.jupiter.api.Test;

import com.a201.backend.task.BoltRegistry.Bolt;

/**
 * 운영자 승인 서버 단계 (task-state.md 7장). 승인을 거치는 작업은 판정이 풀림이면 정비 지시 전에
 * 승인을 기다리고, 거치지 않는 작업은 전과 똑같이 간다.
 */
class TaskApprovalTest {

	private static final Instant T0 = Instant.parse("2026-11-10T01:00:00Z");

	private static final Instant T1 = Instant.parse("2026-11-10T01:00:05Z");

	private static final Instant T2 = Instant.parse("2026-11-10T01:00:30Z");

	private static final List<Bolt> BOLTS = List.of(new Bolt("b01", "HEX3"), new Bolt("b02", "SKT7"));

	@Test
	void looseVerdictWaitsForApprovalInsteadOfSendingMaintenance() {
		Task task = approvalTask();

		EventHandling handling = finishInspection(task, RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK);

		assertThat(handling.kind()).isEqualTo(EventHandling.Kind.APPLIED);
		assertThat(handling.nextOrder()).as("정비 지시를 보내지 않는다").isEmpty();
		assertThat(task.getStatus()).as("서버 단계 동안 작업은 RUNNING 이다").isEqualTo(TaskStatus.RUNNING);
		assertThat(task.getInspectionVerdict()).isEqualTo(InspectionVerdict.LOOSE);
		assertThat(task.getServerStage()).isEqualTo(ServerStage.APPROVAL);
		assertThat(task.getServerStageStartedAt()).isEqualTo(T1);
		assertThat(task.getApproval()).isNull();
		assertThat(task.getSteps()).as("정비·복귀 단계는 승인·거절 뒤에 붙인다").hasSize(3);
		assertThat(task.getOrders()).hasSize(1);
		assertThat(task.getCurrentStepType()).as("로봇이 하고 있는 단계가 없다").isNull();
	}

	@Test
	void approvalSendsTheSameMaintenanceOrderAsATaskWithoutApproval() {
		Task plain = newTask();
		RobotOrder expected = finishInspection(plain, RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.LOOSE_SUSPECTED)
			.nextOrder()
			.orElseThrow();
		Task task = approvalTask();
		finishInspection(task, RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.LOOSE_SUSPECTED);

		RobotOrder maintenance = task.decideApproval(true, "  마킹 어긋남 확인  ", null, T2);

		assertThat(maintenance.orderType()).isEqualTo(OrderType.MAINTENANCE);
		assertThat(maintenance.bitId()).isEqualTo("HEX3");
		assertThat(maintenance.steps()).isEqualTo(expected.steps());
		assertThat(maintenance.orderId()).isEqualTo(expected.orderId());
		assertThat(stepTypes(task)).as("승인한 뒤의 계획은 승인 없는 작업과 같다").isEqualTo(stepTypes(plain));
		assertThat(task.getServerStage()).isNull();
		assertThat(task.getServerStageStartedAt()).isNull();
		assertThat(task.getApproval().isApproved()).isTrue();
		assertThat(task.getApproval().getNote()).isEqualTo("마킹 어긋남 확인");
		assertThat(task.getApproval().getDecidedAt()).isEqualTo(T2);
		assertThat(task.getStatus()).isEqualTo(TaskStatus.RUNNING);
		assertThat(task.getStatusChanges()).as("승인은 상태 전이가 아니다").hasSize(2);
	}

	@Test
	void approvedTaskCompletesAfterMaintenanceAndReturn() {
		Task task = approvalTask();
		finishInspection(task, RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK);
		RobotOrder maintenance = task.decideApproval(true, null, null, T2);

		succeedSteps(task, maintenance);
		task.recordInspection(maintenance.orderId(), inspected("b01", RobotVerdict.OK), T2);
		RobotOrder ret = task.finishOrder(maintenance.orderId(), completed(), T2).nextOrder().orElseThrow();
		assertThat(ret.orderType()).isEqualTo(OrderType.RETURN);
		succeedSteps(task, ret);
		task.finishOrder(ret.orderId(), completed(), T2);

		assertThat(task.getStatus()).isEqualTo(TaskStatus.COMPLETED);
		assertThat(task.getApproval().isApproved()).as("승인 기록은 끝난 뒤에도 남는다").isTrue();
	}

	@Test
	void rejectionSendsReturnOnlyAndTaskEndsEscalated() {
		Task task = approvalTask();
		finishInspection(task, RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK);

		RobotOrder ret = task.decideApproval(false, " ", null, T2);

		assertThat(ret.orderType()).isEqualTo(OrderType.RETURN);
		assertThat(ret.steps()).extracting(RobotOrder.Step::action).containsExactly(StepType.UNDOCK, StepType.NAVIGATE);
		assertThat(task.getSteps()).extracting(TaskStep::getOrderType)
			.as("정비 단계를 붙이지 않는다")
			.containsExactly(OrderType.INSPECTION, OrderType.INSPECTION, OrderType.INSPECTION, OrderType.RETURN,
					OrderType.RETURN);
		assertThat(task.getServerStage()).isNull();
		assertThat(task.getApproval().isApproved()).isFalse();
		assertThat(task.getApproval().getNote()).as("빈 메모는 남기지 않는다").isNull();

		succeedSteps(task, ret);
		task.finishOrder(ret.orderId(), completed(), T2);

		assertThat(task.getInspectionVerdict()).as("판정은 그대로 둔다").isEqualTo(InspectionVerdict.LOOSE);
		assertThat(task.getStatus()).as("정비하지 않은 풀림은 사람이 보게 넘긴다").isEqualTo(TaskStatus.ESCALATED);
		task.resolveInspection("직접 조임", null, T2);
		assertThat(task.getInspectionResolution().getNote()).isEqualTo("직접 조임");
	}

	/** 거절한 뒤 복귀 지시가 실패해 멈췄다가 재개해도 거절은 그대로다 */
	@Test
	void rejectedTaskStillEscalatesWhenReturnIsResentAfterFailure() {
		Task task = approvalTask();
		finishInspection(task, RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK);
		RobotOrder ret = task.decideApproval(false, null, null, T2);
		task.recordStepFinished(ret.orderId(), failed(1, StepType.UNDOCK, FailureCode.UNDOCK_FAILED), T2);
		task.finishOrder(ret.orderId(), new OrderReport(OrderResult.FAILED, 1, FailureCode.UNDOCK_FAILED), T2);
		assertThat(task.getStatus()).isEqualTo(TaskStatus.HALTED);

		RobotOrder again = task.resume(T2).orElseThrow();

		assertThat(again.orderType()).isEqualTo(OrderType.RETURN);
		succeedSteps(task, again);
		task.finishOrder(again.orderId(), completed(), T2);
		assertThat(task.getStatus()).isEqualTo(TaskStatus.ESCALATED);
	}

	/**
	 * 거절한 뒤 복귀 지시만 남은 멈춘 작업을 종료해도 복귀가 끝났을 때처럼 ESCALATED 다 (task-state.md 9장 9번,
	 * #180). 판정이 풀림이라고 COMPLETED 로 끝내면 정비하지 않은 풀림이 점검 요청에서 빠진다.
	 */
	@Test
	void abortDuringReturnAfterRejectionStillEscalates() {
		Task task = approvalTask();
		finishInspection(task, RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK);
		RobotOrder ret = task.decideApproval(false, null, null, T2);
		task.acceptOrder(ret.orderId(), T2);
		task.finishOrder(ret.orderId(),
				new OrderReport(OrderResult.FAILED, ret.steps().getFirst().seq(), FailureCode.NAV_FAILED), T2);
		assertThat(task.getStatus()).isEqualTo(TaskStatus.HALTED);

		task.abort(T2);

		assertThat(task.getInspectionVerdict()).as("판정은 그대로 둔다").isEqualTo(InspectionVerdict.LOOSE);
		assertThat(task.getStatus()).as("정비하지 않은 풀림은 종료해도 점검 요청으로 남는다").isEqualTo(TaskStatus.ESCALATED);
		task.resolveInspection("직접 조임", null, T2);
		assertThat(task.getInspectionResolution()).as("점검 요청 처리도 받는다").isNotNull();
	}

	@Test
	void verdictsOtherThanLooseDoNotWait() {
		Task noIssue = approvalTask();
		RobotOrder ret = finishInspection(noIssue, RobotVerdict.OK, RobotVerdict.OK).nextOrder().orElseThrow();

		assertThat(ret.orderType()).isEqualTo(OrderType.RETURN);
		assertThat(noIssue.getServerStage()).isNull();
		assertThatThrownBy(() -> noIssue.decideApproval(true, null, null, T2))
			.isInstanceOf(InvalidTaskTransitionException.class);

		Task undetermined = approvalTask();
		RobotOrder alsoRet = finishInspection(undetermined, RobotVerdict.UNKNOWN, RobotVerdict.OK).nextOrder()
			.orElseThrow();

		assertThat(alsoRet.orderType()).isEqualTo(OrderType.RETURN);
		assertThat(undetermined.getServerStage()).isNull();
	}

	@Test
	void taskWithoutApprovalGoesStraightToMaintenance() {
		Task task = newTask();

		RobotOrder maintenance = finishInspection(task, RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK).nextOrder()
			.orElseThrow();

		assertThat(task.isApprovalRequired()).isFalse();
		assertThat(maintenance.orderType()).isEqualTo(OrderType.MAINTENANCE);
		assertThat(task.getServerStage()).isNull();
		assertThatThrownBy(() -> task.decideApproval(true, null, null, T2))
			.isInstanceOf(InvalidTaskTransitionException.class);
		assertThat(task.getApproval()).isNull();
		assertThat(task.getOrders()).as("거부한 승인은 지시를 만들지 않는다").hasSize(2);
	}

	@Test
	void decisionIsTakenOnlyWhileWaitingAndOnlyOnce() {
		Task task = approvalTask();
		assertThatThrownBy(() -> task.decideApproval(true, null, null, T0)).as("시작 전")
			.isInstanceOf(InvalidTaskTransitionException.class);
		RobotOrder inspection = task.start(T0);
		assertThatThrownBy(() -> task.decideApproval(true, null, null, T0)).as("점검 중")
			.isInstanceOf(InvalidTaskTransitionException.class);
		finishInspection(task, inspection, RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK);

		task.decideApproval(true, "첫 결정", null, T2);

		assertThatThrownBy(() -> task.decideApproval(false, "뒤집기", null, T2))
			.isInstanceOf(InvalidTaskTransitionException.class);
		assertThat(task.getApproval().isApproved()).as("처음 결정을 지킨다").isTrue();
		assertThat(task.getApproval().getNote()).isEqualTo("첫 결정");
		assertThat(task.getOrders()).hasSize(2);
	}

	/** 승인을 기다리다 중단한 작업은 재개해야 승인할 수 있고, 재개하면 이어서 기다린다 */
	@Test
	void stopWhileWaitingKeepsTheStageAndResumeKeepsWaiting() {
		Task task = approvalTask();
		finishInspection(task, RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK);

		task.requestStop(T2);

		assertThat(task.getStatus()).isEqualTo(TaskStatus.HALTED);
		assertThat(task.getHaltReason()).isEqualTo(FailureCode.STOP_REQUESTED);
		assertThat(task.getServerStage()).as("재개하면 이어 갈 단계").isEqualTo(ServerStage.APPROVAL);
		assertThatThrownBy(() -> task.decideApproval(true, null, null, T2)).as("멈춘 동안")
			.isInstanceOf(InvalidTaskTransitionException.class);
		assertThat(task.getApproval()).isNull();

		assertThat(task.resume(T2)).as("보낼 지시가 없다").isEmpty();

		assertThat(task.getStatus()).isEqualTo(TaskStatus.RUNNING);
		assertThat(task.getServerStage()).isEqualTo(ServerStage.APPROVAL);
		assertThat(task.getServerStageStartedAt()).as("처음 기다리기 시작한 시각").isEqualTo(T1);
		assertThat(task.getOrders()).hasSize(1);
		assertThat(task.decideApproval(true, null, null, T2).orderType()).isEqualTo(OrderType.MAINTENANCE);
	}

	@Test
	void abortWhileWaitingEndsTheStageWithoutADecision() {
		Task task = approvalTask();
		finishInspection(task, RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK);
		task.requestStop(T2);

		task.abort(T2);

		assertThat(task.getStatus()).isEqualTo(TaskStatus.ABORTED);
		assertThat(task.getServerStage()).as("끝난 작업에는 서버 단계가 없다").isNull();
		assertThat(task.getServerStageStartedAt()).isNull();
		assertThat(task.getApproval()).isNull();
		assertThatThrownBy(() -> task.decideApproval(true, null, null, T2))
			.isInstanceOf(InvalidTaskTransitionException.class);
	}

	@Test
	void approvalIsRequiredOnlyBeforeStart() {
		Task task = newTask();
		task.start(T0);

		assertThatThrownBy(task::requireApproval).isInstanceOf(InvalidTaskTransitionException.class);
		assertThat(task.isApprovalRequired()).isFalse();
	}

	// --- 준비 ---

	private static Task newTask() {
		return Task.create("mm-01", "eq-lin-01", 7L, BOLTS, T0);
	}

	private static Task approvalTask() {
		Task task = newTask();
		task.requireApproval();
		assertThat(task.isApprovalRequired()).isTrue();
		return task;
	}

	/** 작업을 시작하고 점검 지시를 b01, b02 결과와 함께 끝낸다 */
	private static EventHandling finishInspection(Task task, RobotVerdict b01, RobotVerdict b02) {
		return finishInspection(task, task.start(T0), b01, b02);
	}

	private static EventHandling finishInspection(Task task, RobotOrder inspection, RobotVerdict b01,
			RobotVerdict b02) {
		task.acceptOrder(inspection.orderId(), T0);
		succeedSteps(task, inspection);
		task.recordInspection(inspection.orderId(), inspected("b01", b01), T1);
		task.recordInspection(inspection.orderId(), inspected("b02", b02), T1);
		return task.finishOrder(inspection.orderId(), completed(), T1);
	}

	private static void succeedSteps(Task task, RobotOrder order) {
		task.acceptOrder(order.orderId(), T1);
		order.steps().forEach(step -> {
			task.recordStepStarted(order.orderId(), step.seq(), step.action(), T0, T0);
			task.recordStepFinished(order.orderId(), succeeded(step.seq(), step.action()), T1);
		});
	}

	private static List<String> stepTypes(Task task) {
		return task.getSteps().stream().map(step -> step.getOrderType() + ":" + step.getStep()).toList();
	}

}
