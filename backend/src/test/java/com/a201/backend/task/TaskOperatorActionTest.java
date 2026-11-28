package com.a201.backend.task;

import static com.a201.backend.task.TaskTest.completed;
import static com.a201.backend.task.TaskTest.inspected;
import static com.a201.backend.task.TaskTest.succeeded;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.time.Instant;
import java.util.List;

import org.junit.jupiter.api.Test;

import com.a201.backend.task.BoltRegistry.Bolt;

/**
 * 운영자 중단·재개·종료를 남기는 작업 쪽 규칙 (task-state.md 9장).
 * 즉시 명령의 로봇 응답(조작 id 가 필요하다)은 OperatorCommandTests 에서 본다.
 * 2차: 재개·종료 때 로봇 state 로 정하는 것과 멈춘 작업인데 로봇이 움직일 때의 pause (통신 규격 6.4).
 */
class TaskOperatorActionTest {

	private static final Instant T0 = Instant.parse("2026-11-03T01:00:00Z");

	private static final Instant T1 = Instant.parse("2026-11-03T01:00:05Z");

	private static final Instant T2 = Instant.parse("2026-11-03T01:00:10Z");

	private static final Instant T3 = Instant.parse("2026-11-03T01:00:15Z");

	private static final List<Bolt> BOLTS = List.of(new Bolt("b01", "HEX3"));

	/** 연결돼 있고 실행 중인 지시가 없는 로봇. 지시가 이미 끝난 작업에서는 로봇 state 를 보지 않는다 */
	private static final RobotView ROBOT_WITHOUT_ORDER = new RobotView(true, true, null, null);

	@Test
	void stopHaltsFirstAndAsksForPause() {
		Task task = newTask();
		RobotOrder order = runningOrder(task);

		OperatorAction stop = task.requestStop(T1);

		assertThat(task.getStatus()).isEqualTo(TaskStatus.HALTED);
		assertThat(task.getHaltReason()).isEqualTo(FailureCode.STOP_REQUESTED);
		assertThat(task.getSteps().getFirst().getStatus()).as("실행 중이던 단계").isEqualTo(StepStatus.STOPPED);
		assertThat(stop.getAction()).isEqualTo(OperatorActionType.STOP);
		assertThat(stop.getResult()).isEqualTo(OperatorActionResult.PENDING);
		assertThat(stop.awaitsInstantAction()).as("pause 를 보낸다").isTrue();
		assertThat(stop.getRequestedAt()).isEqualTo(T1);
		assertThat(task.getOperatorActions()).containsExactly(stop);
		assertThat(task.getLatestOrder()).get().extracting(TaskOrder::getOrderId).isEqualTo(order.orderId());
	}

	/** task-state.md 9장 4번: 중단한 뒤 온 지시 완료로 다음 지시가 나가지 않는다 */
	@Test
	void orderFinishedAfterStopIsOnlyRecorded() {
		Task task = newTask();
		RobotOrder order = runningOrder(task);
		task.requestStop(T1);

		order.steps().forEach(step -> task.recordStepFinished(order.orderId(), succeeded(step.seq(), step.action()), T2));
		task.recordInspection(order.orderId(), inspected("b01", RobotVerdict.OK), T2);
		EventHandling finished = task.finishOrder(order.orderId(), completed(), T2);

		assertThat(finished.kind()).isEqualTo(EventHandling.Kind.RECORDED_ONLY);
		assertThat(finished.nextOrder()).isEmpty();
		assertThat(task.getStatus()).isEqualTo(TaskStatus.HALTED);
	}

	@Test
	void stopNeedsRunningTask() {
		Task task = newTask();

		assertThatThrownBy(() -> task.requestStop(T1)).isInstanceOf(InvalidTaskTransitionException.class);
		assertThat(task.getOperatorActions()).isEmpty();
	}

	/** task-state.md 9장 1번: 일시정지한 지시는 로봇이 resume 을 받아들인 뒤에 RUNNING 이 된다 */
	@Test
	void resumeOfPausedOrderWaitsForRobot() {
		Task task = newTask();
		RobotOrder order = runningOrder(task);
		task.requestStop(T1);

		Task.ResumeRequest resume = task.requestResume(robotAt(order, "PAUSED"), T2);

		assertThat(resume.order()).as("새 지시를 보내지 않는다").isNull();
		assertThat(resume.action().getAction()).isEqualTo(OperatorActionType.RESUME);
		assertThat(resume.action().awaitsInstantAction()).as("resume 을 보낸다").isTrue();
		assertThat(task.getStatus()).isEqualTo(TaskStatus.HALTED);
	}

	@Test
	void secondResumeWhileFirstIsPendingIsRejected() {
		Task task = newTask();
		RobotOrder order = runningOrder(task);
		task.requestStop(T1);
		task.requestResume(robotAt(order, "PAUSED"), T2);

		assertThatThrownBy(() -> task.requestResume(robotAt(order, "PAUSED"), T3))
			.isInstanceOf(TaskConflictException.class)
			.satisfies(e -> assertThat(((TaskConflictException) e).reason())
				.isEqualTo(TaskConflictException.Reason.RESUME_PENDING));
		assertThat(task.getOperatorActions()).hasSize(2);
	}

	/** 결정 5 (2026-11-03): 새 지시로 재개하면 보내는 즉시 RUNNING 이고, 조작 결과는 그 지시를 따른다 */
	@Test
	void resumeAfterFailedOrderSendsNewOrderAndFollowsIt() {
		Task task = newTask();
		RobotOrder order = runningOrder(task);
		task.finishOrder(order.orderId(), new OrderReport(OrderResult.FAILED, 1, FailureCode.NAV_FAILED), T1);

		Task.ResumeRequest resume = task.requestResume(ROBOT_WITHOUT_ORDER, T2);

		assertThat(task.getStatus()).isEqualTo(TaskStatus.RUNNING);
		assertThat(resume.order()).isNotNull();
		OperatorAction action = resume.action();
		assertThat(action.getOrderId()).isEqualTo(resume.order().orderId());
		assertThat(action.awaitsInstantAction()).as("즉시 명령은 보내지 않는다").isFalse();
		assertThat(task.settleResumeOrders(T2)).as("아직 수락 전").isEmpty();

		task.acceptOrder(resume.order().orderId(), T3);

		assertThat(task.settleResumeOrders(T3)).containsExactly(action);
		assertThat(action.getResult()).isEqualTo(OperatorActionResult.ACCEPTED);
		assertThat(action.getRespondedAt()).isEqualTo(T3);
		assertThat(task.settleResumeOrders(T3)).as("한 번만 바뀐다").isEmpty();
	}

	@Test
	void resumedOrderRejectedOrUnansweredSettlesAction() {
		Task rejected = haltedAfterFailure();
		Task.ResumeRequest first = rejected.requestResume(ROBOT_WITHOUT_ORDER, T2);
		rejected.rejectOrder(first.order().orderId(), "BUSY", T3);

		rejected.settleResumeOrders(T3);

		assertThat(first.action().getResult()).isEqualTo(OperatorActionResult.REJECTED);
		assertThat(first.action().getRejectReason()).isEqualTo("BUSY");
		assertThat(rejected.getStatus()).as("시작할 때처럼 다시 멈춘다").isEqualTo(TaskStatus.HALTED);

		Task unanswered = haltedAfterFailure();
		Task.ResumeRequest second = unanswered.requestResume(ROBOT_WITHOUT_ORDER, T2);
		unanswered.markNoResponse(second.order().orderId(), T3);
		unanswered.settleResumeOrders(T3);

		assertThat(second.action().getResult()).isEqualTo(OperatorActionResult.NO_ACK);

		unanswered.acceptOrder(second.order().orderId(), T3);
		unanswered.settleResumeOrders(T3);

		assertThat(second.action().getResult()).as("늦은 수락은 기록을 고친다 (통신 규격 6.1)")
			.isEqualTo(OperatorActionResult.ACCEPTED);
	}

	/** 복귀 지시가 멈춘 동안 끝났으면 재개는 판정대로 끝낼 뿐 보낼 것이 없다 */
	@Test
	void resumeWithNothingToSendIsNotSent() {
		Task task = newTask();
		RobotOrder inspection = runningOrder(task);
		task.recordInspection(inspection.orderId(), inspected("b01", RobotVerdict.OK), T1);
		RobotOrder ret = task.finishOrder(inspection.orderId(), completed(), T1).nextOrder().orElseThrow();
		task.acceptOrder(ret.orderId(), T1);
		task.requestStop(T1);
		task.finishOrder(ret.orderId(), completed(), T2);

		Task.ResumeRequest resume = task.requestResume(ROBOT_WITHOUT_ORDER, T3);

		assertThat(resume.order()).isNull();
		assertThat(resume.action().getResult()).isEqualTo(OperatorActionResult.NOT_SENT);
		assertThat(resume.action().getRespondedAt()).isEqualTo(T3);
		assertThat(task.getStatus()).isEqualTo(TaskStatus.DISMISSED);
	}

	/** 결정 3 (2026-11-03): 지시가 살아 있으면 cancel 만 보내고, 복귀 지시는 보내지 않는다 */
	@Test
	void abortSendsCancelOnlyWhileOrderIsAlive() {
		Task paused = newTask();
		RobotOrder order = runningOrder(paused);
		paused.requestStop(T1);

		OperatorAction cancel = paused.requestAbort(robotAt(order, "PAUSED"), T2);

		assertThat(paused.getStatus()).isEqualTo(TaskStatus.ABORTED);
		assertThat(cancel.getAction()).isEqualTo(OperatorActionType.ABORT);
		assertThat(cancel.awaitsInstantAction()).isTrue();
		assertThat(paused.getOrders()).as("복귀 지시 없음").hasSize(1);

		Task pending = newTask();
		assertThat(pending.requestAbort(RobotView.UNKNOWN, T1).getResult()).as("시작 전").isEqualTo(OperatorActionResult.NOT_SENT);
		assertThat(pending.getStatus()).isEqualTo(TaskStatus.ABORTED);

		assertThat(haltedAfterFailure().requestAbort(ROBOT_WITHOUT_ORDER, T2).getResult()).as("지시가 이미 실패로 끝남")
			.isEqualTo(OperatorActionResult.NOT_SENT);
	}

	/** task-state.md 9장 9번: 멈춘 복귀 지시만 남았을 때 종료하면 cancel 은 그대로 보내고 판정대로 끝난다 */
	@Test
	void abortDuringPausedReturnCancelsAndEndsByVerdict() {
		Task task = newTask();
		RobotOrder inspection = task.start(T0);
		task.acceptOrder(inspection.orderId(), T0);
		inspection.steps().forEach(step -> {
			task.recordStepStarted(inspection.orderId(), step.seq(), step.action(), T0, T0);
			task.recordStepFinished(inspection.orderId(), succeeded(step.seq(), step.action()), T0);
		});
		task.recordInspection(inspection.orderId(), inspected("b01", RobotVerdict.UNKNOWN), T0);
		RobotOrder ret = task.finishOrder(inspection.orderId(), completed(), T1).nextOrder().orElseThrow();
		assertThat(ret.orderType()).isEqualTo(OrderType.RETURN);
		task.acceptOrder(ret.orderId(), T1);
		task.recordStepStarted(ret.orderId(), ret.steps().getFirst().seq(), ret.steps().getFirst().action(), T1, T1);
		task.requestStop(T1);

		OperatorAction cancel = task.requestAbort(robotAt(ret, "PAUSED"), T2);

		assertThat(task.getStatus()).as("판정 불가는 점검 요청으로 남는다").isEqualTo(TaskStatus.ESCALATED);
		assertThat(cancel.getAction()).isEqualTo(OperatorActionType.ABORT);
		assertThat(cancel.awaitsInstantAction()).as("멈춘 복귀 지시는 cancel 로 끝낸다").isTrue();
		assertThat(task.getOrders()).as("새 지시는 보내지 않는다").hasSize(2);
	}

	@Test
	void abortNeedsPendingOrHaltedTask() {
		Task task = newTask();
		runningOrder(task);

		assertThatThrownBy(() -> task.requestAbort(RobotView.UNKNOWN, T1)).isInstanceOf(InvalidTaskTransitionException.class);
		assertThat(task.getOperatorActions()).isEmpty();
		assertThat(task.getStatus()).isEqualTo(TaskStatus.RUNNING);
	}

	@Test
	void actionIdCarriesOperatorActionId() {
		assertThat(OperatorAction.actionId(31)).isEqualTo("ia-31");
		assertThat(OperatorAction.idOf("ia-31")).contains(31L);
		assertThat(OperatorAction.idOf("ia-x")).isEmpty();
		assertThat(OperatorAction.idOf("stop-1")).isEmpty();
		assertThat(OperatorAction.idOf(null)).isEmpty();
	}

	/** task-state.md 9장 7번: 로봇이 재시작해 수락한 지시를 잃었으면 LOST 로 끝내고 멈춘 단계부터 새 지시를 보낸다 */
	@Test
	void resumeWhenRobotLostOrderSendsNewOrder() {
		Task task = newTask();
		RobotOrder lost = runningOrder(task);
		task.requestStop(T1);

		Task.ResumeRequest resume = task.requestResume(ROBOT_WITHOUT_ORDER, T2);

		assertThat(order(task, lost.orderId()).getStatus()).isEqualTo(OrderStatus.LOST);
		assertThat(order(task, lost.orderId()).getFinishedAt()).isEqualTo(T2);
		assertThat(resume.order()).as("실행 중이던 NAVIGATE 부터").isNotNull();
		assertThat(resume.order().steps().getFirst().action()).isEqualTo(StepType.NAVIGATE);
		assertThat(resume.action().getOrderId()).isEqualTo(resume.order().orderId());
		assertThat(task.getStatus()).isEqualTo(TaskStatus.RUNNING);
	}

	/** 결정 (2026-11-03): 로봇은 지시를 끝냈는데 서버가 결과를 못 받았으면 결과 없이 다음 단계를 정하지 않는다 */
	@Test
	void resumeWaitsForResultRobotAlreadyReported() {
		for (String finished : List.of("COMPLETED", "FAILED", "CANCELLED")) {
			Task task = newTask();
			RobotOrder order = runningOrder(task);
			task.requestStop(T1);

			assertThatThrownBy(() -> task.requestResume(robotAt(order, finished), T2))
				.isInstanceOf(TaskConflictException.class)
				.satisfies(e -> assertThat(((TaskConflictException) e).reason())
					.isEqualTo(TaskConflictException.Reason.ORDER_RESULT_PENDING));
			assertThat(task.getOperatorActions()).as(finished).hasSize(1);
			assertThat(order(task, order.orderId()).getStatus()).isEqualTo(OrderStatus.ACCEPTED);
			assertThat(task.getStatus()).isEqualTo(TaskStatus.HALTED);
		}
	}

	@Test
	void resumeWaitsForAcceptanceOfOrderNotYetSeen() {
		Task task = newTask();
		RobotOrder sent = task.start(T0);
		task.requestStop(T1);

		assertThatThrownBy(() -> task.requestResume(ROBOT_WITHOUT_ORDER, T2))
			.isInstanceOf(TaskConflictException.class)
			.satisfies(e -> assertThat(((TaskConflictException) e).reason())
				.isEqualTo(TaskConflictException.Reason.ORDER_RESULT_PENDING));
		assertThat(order(task, sent.orderId()).getStatus()).as("곧 수락·응답 없음이 정해진다").isEqualTo(OrderStatus.SENT);
	}

	@Test
	void abortSkipsCancelWhenRobotNoLongerRunsTheOrder() {
		Task finished = newTask();
		RobotOrder done = runningOrder(finished);
		finished.requestStop(T1);
		assertThat(finished.requestAbort(robotAt(done, "COMPLETED"), T2).getResult()).as("로봇이 이미 끝냄")
			.isEqualTo(OperatorActionResult.NOT_SENT);
		assertThat(order(finished, done.orderId()).getStatus()).as("결과는 ORDER_FINISHED 가 정한다")
			.isEqualTo(OrderStatus.ACCEPTED);

		Task lostTask = newTask();
		RobotOrder lost = runningOrder(lostTask);
		lostTask.requestStop(T1);
		assertThat(lostTask.requestAbort(ROBOT_WITHOUT_ORDER, T2).getResult()).as("로봇이 잃음")
			.isEqualTo(OperatorActionResult.NOT_SENT);
		assertThat(order(lostTask, lost.orderId()).getStatus()).isEqualTo(OrderStatus.LOST);
	}

	@Test
	void abortFollowsServerRecordWhenRobotStateCannotBeTrusted() {
		Task offline = newTask();
		runningOrder(offline);
		offline.requestStop(T1);
		assertThat(offline.requestAbort(new RobotView(false, true, null, null), T2).awaitsInstantAction())
			.as("끊긴 로봇의 낡은 state 는 보지 않는다").isTrue();

		Task notYetAccepted = newTask();
		notYetAccepted.start(T0);
		notYetAccepted.requestStop(T1);
		assertThat(notYetAccepted.requestAbort(ROBOT_WITHOUT_ORDER, T2).awaitsInstantAction()).as("곧 수락될 수 있다")
			.isTrue();
	}

	/** task-state.md 9장 6번 (2026-11-03 결정): 멈춘 작업인데 로봇이 움직이면 서버가 pause 를 보낸다 */
	@Test
	void haltedTaskWhoseOrderRunsGetsServerPause() {
		Task task = newTask();
		RobotOrder order = task.start(T0);
		task.markNoResponse(order.orderId(), T1);
		task.acceptOrder(order.orderId(), T2);

		OperatorAction pause = task.requestHaltedOrderPause(order.orderId(), T2).orElseThrow();

		assertThat(pause.getAction()).isEqualTo(OperatorActionType.STOP);
		assertThat(pause.getSource()).isEqualTo(OperatorActionSource.SERVER);
		assertThat(pause.awaitsInstantAction()).as("pause 를 보낸다").isTrue();
		assertThat(task.getStatus()).as("작업 상태는 그대로").isEqualTo(TaskStatus.HALTED);
		assertThat(task.requestHaltedOrderPause(order.orderId(), T3)).as("결과를 기다리는 pause 가 있다").isEmpty();

		pause.respond(false, "NOT_RUNNING", T3);

		assertThat(task.requestHaltedOrderPause(order.orderId(), T3)).as("결과가 정해진 뒤에는 다시 보낼 수 있다").isPresent();
		assertThat(task.requestHaltedOrderPause("ord-999-1", T3)).as("다른 작업의 지시").isEmpty();
	}

	@Test
	void serverPauseIsNotSentWhileResumeIsAwaitedOrTaskRuns() {
		Task task = newTask();
		RobotOrder order = runningOrder(task);
		assertThat(task.requestHaltedOrderPause(order.orderId(), T1)).as("RUNNING").isEmpty();

		OperatorAction stop = task.requestStop(T1);
		stop.respond(true, null, T1);
		assertThat(stop.getSource()).isEqualTo(OperatorActionSource.OPERATOR);
		task.requestResume(robotAt(order, "PAUSED"), T2);

		assertThat(task.requestHaltedOrderPause(order.orderId(), T3)).as("로봇이 resume 을 받아 움직이는 것이 맞다").isEmpty();
	}

	/** 리뷰 지적 (2026-11-03): orderState 가 빠진 state 로 재개·종료가 오류를 내지 않는다 */
	@Test
	void stateWithoutOrderStateIsTreatedAsNotFinished() {
		assertThat(RobotView.isMoving(null)).isFalse();
		assertThat(RobotView.isFinished(null)).isFalse();

		Task resumed = newTask();
		RobotOrder order = runningOrder(resumed);
		resumed.requestStop(T1);
		assertThat(resumed.requestResume(robotAt(order, null), T2).action().awaitsInstantAction()).as("resume 을 보낸다")
			.isTrue();

		Task aborted = newTask();
		RobotOrder other = runningOrder(aborted);
		aborted.requestStop(T1);
		assertThat(aborted.requestAbort(robotAt(other, null), T2).awaitsInstantAction()).as("cancel 을 보낸다").isTrue();
	}

	private static Task newTask() {
		return Task.create("mm-01", "eq-lin-01", null, BOLTS, T0);
	}

	/** 연결돼 있고 state 에 그 지시가 그 상태로 보이는 로봇 */
	private static RobotView robotAt(RobotOrder order, String orderState) {
		return new RobotView(true, true, order.orderId(), orderState);
	}

	private static TaskOrder order(Task task, String orderId) {
		return task.getOrders().stream().filter(o -> o.getOrderId().equals(orderId)).findFirst().orElseThrow();
	}

	/** 시작해서 점검 지시를 수락하고 첫 단계를 실행 중인 작업 */
	private static RobotOrder runningOrder(Task task) {
		RobotOrder order = task.start(T0);
		task.acceptOrder(order.orderId(), T0);
		task.recordStepStarted(order.orderId(), 1, StepType.NAVIGATE, T0, T0);
		return order;
	}

	/** 점검 지시가 실패해 멈춘 작업 */
	private static Task haltedAfterFailure() {
		Task task = newTask();
		RobotOrder order = runningOrder(task);
		task.finishOrder(order.orderId(), new OrderReport(OrderResult.FAILED, 1, FailureCode.NAV_FAILED), T1);
		assertThat(task.getStatus()).isEqualTo(TaskStatus.HALTED);
		return task;
	}

}
