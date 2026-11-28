package com.a201.backend.robot;

import static com.a201.backend.robot.FakeRobot.action;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.awaitility.Awaitility.await;

import java.time.Duration;
import java.time.Instant;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;

import com.a201.backend.TestLogin;
import com.a201.backend.task.FailureCode;
import com.a201.backend.task.OperatorAction;
import com.a201.backend.task.OperatorActionResult;
import com.a201.backend.task.OperatorActionSource;
import com.a201.backend.task.OperatorActionType;
import com.a201.backend.task.OperatorRequest;
import com.a201.backend.task.OrderReport;
import com.a201.backend.task.OrderStatus;
import com.a201.backend.task.OrderResult;
import com.a201.backend.task.StepStatus;
import com.a201.backend.task.Task;
import com.a201.backend.task.TaskConflictException;
import com.a201.backend.task.TaskStatus;
import com.a201.backend.task.TaskStep;

import tools.jackson.databind.JsonNode;

/**
 * 운영자 중단·재개·종료와 즉시 명령 결과 (API 4.5~4.7, 통신 규격 4.5·6.1).
 * 2차: 멈춘 작업인데 로봇이 움직일 때 서버가 보내는 pause, 재개·종료 때 로봇 state 로 정하는 것 (통신 규격 6.4).
 * 작업 상태 전이와 로봇 정지 명령이라 사람 리뷰 2인 대상이다 ({@link OperatorCommands}, {@link InstantActionCheck},
 * {@link HaltedOrderCheck}).
 */
class OperatorCommandTests extends RobotMqttTestBase {

	/** 오지 않아야 하는 메시지를 기다리는 시간 */
	private static final Duration QUIET = Duration.ofMillis(500);

	@Autowired
	OperatorCommands commands;

	@Autowired
	RobotLink link;

	@Test
	void stopHaltsTaskSendsPauseAndRobotFinishIsAccepted() throws Exception {
		Task task = runningTask();

		OperatorRequest stop = commands.stop(task.getId(), operator());

		assertThat(stop.result()).isEqualTo(OperatorActionResult.PENDING);
		assertThat(stop.taskStatus()).isEqualTo(TaskStatus.HALTED);
		assertThat(task(task.getId()).getHaltReason()).isEqualTo(FailureCode.STOP_REQUESTED);
		JsonNode pause = instantAction();
		assertThat(pause.get("robotId").asString()).isEqualTo(ROBOT);
		assertThat(pause.get("actions")).singleElement().satisfies(sent -> {
			assertThat(sent.get("actionId").asString()).isEqualTo("ia-" + stop.operatorActionId());
			assertThat(sent.get("actionType").asString()).isEqualTo("pause");
		});

		answer(stop, "PAUSED", "FINISHED", null);

		await().atMost(WAIT).until(() -> result(stop) == OperatorActionResult.ACCEPTED);
		assertThat(task(task.getId()).getStatus()).isEqualTo(TaskStatus.HALTED);
	}

	@Test
	void unansweredPauseIsNoAckAfterFiveSecondsAndTaskStaysHalted() throws Exception {
		Task task = runningTask();
		OperatorRequest stop = commands.stop(task.getId(), operator());

		clock.advance(Duration.ofMillis(4900));
		ticker.tick();

		assertThat(result(stop)).isEqualTo(OperatorActionResult.PENDING);

		clock.advance(Duration.ofMillis(100));
		ticker.tick();

		assertThat(result(stop)).isEqualTo(OperatorActionResult.NO_ACK);
		assertThat(task(task.getId()).getStatus()).isEqualTo(TaskStatus.HALTED);
	}

	/** task-state.md 9장 1번 */
	@Test
	void resumeOfPausedOrderRunsOnlyAfterRobotFinishesResume() throws Exception {
		Task task = pausedTask();

		OperatorRequest resume = commands.resume(task.getId(), operator());

		assertThat(resume.taskStatus()).as("로봇이 받아들이기 전").isEqualTo(TaskStatus.HALTED);
		JsonNode sent = instantAction();
		assertThat(sent.get("actions").get(0).get("actionType").asString()).isEqualTo("resume");

		answer(resume, "RUNNING", "FINISHED", null);

		await().atMost(WAIT).until(() -> task(task.getId()).getStatus() == TaskStatus.RUNNING);
		assertThat(result(resume)).isEqualTo(OperatorActionResult.ACCEPTED);
		assertThat(robot.nextOrder(QUIET)).as("살아 있는 지시를 이어 간다").isNull();
		assertThat(robot.nextInstantAction(QUIET)).as("재개가 받아들여진 작업에는 pause 를 보내지 않는다").isNull();
	}

	/** resume 결과를 기다리는 사이 그 지시가 실패로 끝났으면(event 가 먼저 처리됨) FINISHED 가 와도 멈춘 채 둔다 (FR-08) */
	@Test
	void orderFailedWhileWaitingForResumeStaysHalted() throws Exception {
		Task task = pausedTask();
		OperatorRequest resume = commands.resume(task.getId(), operator());
		instantAction();
		taskService.finishOrder(orderOf(task, 1), new OrderReport(OrderResult.FAILED, 1, FailureCode.NAV_FAILED));

		answer(resume, "FAILED", "FINISHED", null);

		await().atMost(WAIT).until(() -> result(resume) == OperatorActionResult.ACCEPTED);
		assertThat(task(task.getId()).getStatus()).isEqualTo(TaskStatus.HALTED);
		assertThat(robot.nextOrder(QUIET)).as("실패한 단계부터 다시 보내는 것은 운영자가 다시 재개할 때").isNull();
	}

	/** 기다리는 사이 그 지시가 성공으로 끝났으면 이어서 판단한다 (중단과 지시 완료가 엇갈림) */
	@Test
	void orderCompletedWhileWaitingForResumeContinues() throws Exception {
		Task task = pausedTask();
		OperatorRequest resume = commands.resume(task.getId(), operator());
		instantAction();
		taskService.finishOrder(orderOf(task, 1), new OrderReport(OrderResult.COMPLETED, null, null));

		answer(resume, "COMPLETED", "FINISHED", null);

		FakeRobot.Received next = robot.nextOrder(WAIT);
		assertThat(next).as("판정 뒤 다음 지시").isNotNull();
		assertThat(next.json().get("orderId").asString()).isEqualTo(orderOf(task, 2));
		assertThat(task(task.getId()).getStatus()).isEqualTo(TaskStatus.RUNNING);
	}

	@Test
	void rejectedResumeKeepsTaskHaltedWithReason() throws Exception {
		Task task = pausedTask();
		OperatorRequest resume = commands.resume(task.getId(), operator());
		instantAction();

		answer(resume, "PAUSED", "FAILED", "NOT_PAUSED");

		await().atMost(WAIT).until(() -> result(resume) == OperatorActionResult.REJECTED);
		assertThat(operatorAction(resume).getRejectReason()).isEqualTo("NOT_PAUSED");
		assertThat(task(task.getId()).getStatus()).isEqualTo(TaskStatus.HALTED);
	}

	@Test
	void resumeNeedsConnectedRobot() {
		Task task = pausedTask();
		sendConnection("CONNECTIONBROKEN");

		assertThatThrownBy(() -> commands.resume(task.getId(), operator())).isInstanceOf(TaskConflictException.class)
			.satisfies(e -> assertThat(((TaskConflictException) e).reason())
				.isEqualTo(TaskConflictException.Reason.ROBOT_OFFLINE));
		assertThat(taskService.history(task.getId()).getOperatorActions()).as("중단만 남는다").hasSize(1);
	}

	@Test
	void secondResumeWhileWaitingIsRejected() throws Exception {
		Task task = pausedTask();
		commands.resume(task.getId(), operator());

		assertThatThrownBy(() -> commands.resume(task.getId(), operator())).isInstanceOf(TaskConflictException.class)
			.satisfies(e -> assertThat(((TaskConflictException) e).reason())
				.isEqualTo(TaskConflictException.Reason.RESUME_PENDING));
	}

	/** 결정 5 (2026-11-03): 끝난 지시는 새 지시로 재개하고, 보내는 즉시 RUNNING 이다 */
	@Test
	void resumeAfterFailedOrderSendsNewOrderAndFollowsItsAcceptance() throws Exception {
		Task task = startTask(EQUIPMENT);
		String first = orderOf(task, 1);
		sendConnection("ONLINE");
		sendState("AUTO", first, "RUNNING");
		taskService.finishOrder(first, new OrderReport(OrderResult.FAILED, 1, FailureCode.NAV_FAILED));

		OperatorRequest resume = commands.resume(task.getId(), operator());

		assertThat(resume.taskStatus()).isEqualTo(TaskStatus.RUNNING);
		assertThat(robot.nextInstantAction(QUIET)).isNull();
		FakeRobot.Received order = robot.nextOrder(WAIT);
		assertThat(order).isNotNull();
		assertThat(order.json().get("orderId").asString()).isEqualTo(orderOf(task, 2));
		assertThat(result(resume)).isEqualTo(OperatorActionResult.PENDING);

		sendState("AUTO", orderOf(task, 2), "RUNNING");

		await().atMost(WAIT).until(() -> result(resume) == OperatorActionResult.ACCEPTED);
	}

	/** 결정 3 (2026-11-03) */
	@Test
	void abortWhilePausedSendsCancelAndNoReturnOrder() throws Exception {
		Task task = pausedTask();

		OperatorRequest abort = commands.abort(task.getId(), operator());

		assertThat(abort.taskStatus()).isEqualTo(TaskStatus.ABORTED);
		assertThat(instantAction().get("actions").get(0).get("actionType").asString()).isEqualTo("cancel");
		assertThat(robot.nextOrder(QUIET)).as("복귀 지시는 보내지 않는다").isNull();

		answer(abort, "IDLE", "FINISHED", null);

		await().atMost(WAIT).until(() -> result(abort) == OperatorActionResult.ACCEPTED);
		assertThat(task(task.getId()).getStatus()).isEqualTo(TaskStatus.ABORTED);
	}

	@Test
	void abortBeforeStartSendsNothing() throws Exception {
		Task task = taskService.create(EQUIPMENT, null);

		OperatorRequest abort = commands.abort(task.getId(), operator());

		assertThat(abort.result()).isEqualTo(OperatorActionResult.NOT_SENT);
		assertThat(abort.taskStatus()).isEqualTo(TaskStatus.ABORTED);
		assertThat(robot.nextInstantAction(QUIET)).isNull();
	}

	/**
	 * 통신 규격 6.1: 응답 없음으로 정리한 뒤 늦게 온 결과는 기록만 고친다.
	 * 그 resume 으로 로봇이 움직이면 서버가 pause 를 보낸다 (6.4, task-state.md 9장 6번)
	 */
	@Test
	void lateResumeAfterNoAckIsPausedByServer() throws Exception {
		Task task = pausedTask();
		OperatorRequest resume = commands.resume(task.getId(), operator());
		instantAction();
		clock.advance(Duration.ofSeconds(5));
		ticker.tick();
		assertThat(result(resume)).isEqualTo(OperatorActionResult.NO_ACK);

		answer(resume, "RUNNING", "FINISHED", null);

		await().atMost(WAIT).until(() -> result(resume) == OperatorActionResult.ACCEPTED);
		assertThat(task(task.getId()).getStatus()).isEqualTo(TaskStatus.HALTED);
		OperatorAction pause = serverPause(task);
		assertThat(instantAction().get("actions").get(0).get("actionId").asString())
			.isEqualTo(OperatorAction.actionId(pause.getId()));
	}

	/** task-state.md 9장 6번 (2026-11-03 결정): 응답 없음으로 멈춘 작업의 지시가 늦게 수락되면 pause 로 멈춘다 */
	@Test
	void lateAcceptanceOfUnansweredOrderIsPausedByServer() throws Exception {
		Task task = startTask(EQUIPMENT);
		sendConnection("ONLINE");
		clock.advance(Duration.ofSeconds(5));
		ticker.tick();
		assertThat(task(task.getId()).getHaltReason()).isEqualTo(FailureCode.NO_RESPONSE);

		sendState("AUTO", orderOf(task, 1), "RUNNING");

		JsonNode sent = instantAction();
		assertThat(sent.get("actions").get(0).get("actionType").asString()).isEqualTo("pause");
		OperatorAction pause = serverPause(task);
		assertThat(sent.get("actions").get(0).get("actionId").asString())
			.isEqualTo(OperatorAction.actionId(pause.getId()));
		assertThat(pause.getResult()).isEqualTo(OperatorActionResult.PENDING);
		assertThat(task(task.getId()).getStatus()).as("작업 상태는 그대로").isEqualTo(TaskStatus.HALTED);

		// 로봇이 거부하고 계속 움직여도 같은 state 에는 다시 보내지 않는다
		awaitState(robot.state("AUTO", orderOf(task, 1), "RUNNING",
				List.of(action(OperatorAction.actionId(pause.getId()), "pause", "FAILED", "NOT_PAUSABLE"))));
		await().atMost(WAIT).until(() -> serverPause(task).getResult() == OperatorActionResult.REJECTED);
		sendState("AUTO", orderOf(task, 1), "RUNNING");

		assertThat(robot.nextInstantAction(QUIET)).isNull();
		assertThat(taskService.history(task.getId()).getOperatorActions()).hasSize(1);
	}

	/**
	 * #181: 서버가 보낸 pause 를 로봇이 받아들이면 열린 시도를 닫는다. 재개 뒤 로봇이 그 단계를 다시 시작하면 새 시도다
	 * (task-state.md 6장, 통신 규격 8장 중단·재개 4번)
	 */
	@Test
	void acceptedServerPauseClosesOpenAttemptSoRestartIsNewAttempt() throws Exception {
		Task task = startTask(EQUIPMENT);
		String order = orderOf(task, 1);
		sendConnection("ONLINE");
		clock.advance(Duration.ofSeconds(5));
		ticker.tick();
		sendEvent("STEP_STARTED", order, "stepSeq", 1, "action", "NAVIGATE", "startedAt", nowMillis());
		sendState("AUTO", order, "RUNNING");
		instantAction();
		OperatorAction pause = serverPause(task);

		clock.advance(Duration.ofSeconds(1));
		Instant pausedAt = clock.instant();
		awaitState(robot.state("PAUSED", order, "PAUSED",
				List.of(action(OperatorAction.actionId(pause.getId()), "pause", "FINISHED", null))));
		await().atMost(WAIT).until(() -> serverPause(task).getResult() == OperatorActionResult.ACCEPTED);

		TaskStep navigate = task(task.getId()).getSteps().getFirst();
		assertThat(navigate.getStatus()).isEqualTo(StepStatus.STOPPED);
		assertThat(navigate.getAttempts()).singleElement().satisfies(attempt -> {
			assertThat(attempt.getHaltReason()).as("작업이 멈춘 이유").isEqualTo(FailureCode.NO_RESPONSE);
			assertThat(attempt.getHaltedAt()).as("로봇이 pause 를 받아들인 때").isEqualTo(pausedAt);
		});

		OperatorRequest resume = commands.resume(task.getId(), operator());
		instantAction();
		answer(resume, "RUNNING", "FINISHED", null);
		await().atMost(WAIT).until(() -> task(task.getId()).getStatus() == TaskStatus.RUNNING);
		sendEvent("STEP_STARTED", order, "stepSeq", 1, "action", "NAVIGATE", "startedAt", nowMillis());

		TaskStep restarted = task(task.getId()).getSteps().getFirst();
		assertThat(restarted.getAttempts()).as("멈춘 시도 뒤 다시 시작했으니 새 시도").hasSize(2);
		assertThat(restarted.getStatus()).isEqualTo(StepStatus.RUNNING);
	}

	/** #181: 중단 요청의 pause 가 로봇에 닿기 전에 시작한 단계도 로봇이 pause 를 받아들이면 닫는다 */
	@Test
	void stepStartedBeforeOperatorPauseArrivedIsClosedWhenPauseIsAccepted() throws Exception {
		Task task = runningTask();
		String order = orderOf(task, 1);
		sendEvent("STEP_STARTED", order, "stepSeq", 1, "action", "NAVIGATE", "startedAt", nowMillis());
		OperatorRequest stop = commands.stop(task.getId(), operator());
		instantAction();
		sendEvent("STEP_FINISHED", order, "stepSeq", 1, "action", "NAVIGATE", "result", "SUCCEEDED", "retries", 0,
				"startedAt", nowMillis(), "finishedAt", nowMillis());
		sendEvent("STEP_STARTED", order, "stepSeq", 2, "action", "DOCK", "startedAt", nowMillis());

		clock.advance(Duration.ofSeconds(1));
		Instant pausedAt = clock.instant();
		answer(stop, "PAUSED", "FINISHED", null);
		await().atMost(WAIT).until(() -> result(stop) == OperatorActionResult.ACCEPTED);

		Task paused = task(task.getId());
		assertThat(paused.getSteps().get(0).getStatus()).as("pause 전에 끝냄").isEqualTo(StepStatus.SUCCEEDED);
		TaskStep dock = paused.getSteps().get(1);
		assertThat(dock.getStatus()).isEqualTo(StepStatus.STOPPED);
		assertThat(dock.getAttempts()).singleElement().satisfies(attempt -> {
			assertThat(attempt.getHaltReason()).isEqualTo(FailureCode.STOP_REQUESTED);
			assertThat(attempt.getHaltedAt()).isEqualTo(pausedAt);
		});
	}

	/** #181: 로봇이 pause 를 거부하면 계속 움직이므로 시도를 열어 둔다 */
	@Test
	void rejectedServerPauseLeavesAttemptOpen() throws Exception {
		Task task = startTask(EQUIPMENT);
		String order = orderOf(task, 1);
		sendConnection("ONLINE");
		clock.advance(Duration.ofSeconds(5));
		ticker.tick();
		sendEvent("STEP_STARTED", order, "stepSeq", 1, "action", "NAVIGATE", "startedAt", nowMillis());
		sendState("AUTO", order, "RUNNING");
		instantAction();
		OperatorAction pause = serverPause(task);

		awaitState(robot.state("AUTO", order, "RUNNING",
				List.of(action(OperatorAction.actionId(pause.getId()), "pause", "FAILED", "NOT_PAUSABLE"))));
		await().atMost(WAIT).until(() -> serverPause(task).getResult() == OperatorActionResult.REJECTED);

		TaskStep navigate = task(task.getId()).getSteps().getFirst();
		assertThat(navigate.getStatus()).isEqualTo(StepStatus.RUNNING);
		assertThat(navigate.getAttempts()).singleElement()
			.satisfies(attempt -> assertThat(attempt.getHaltedAt()).isNull());
	}

	/** 결정 (2026-11-03): 끊겨서 운영자의 pause 가 닿지 않은 로봇이 다시 붙어 계속 움직이면 멈춘다 */
	@Test
	void robotReconnectingWhileRunningHaltedOrderIsPaused() throws Exception {
		Task task = runningTask();
		sendConnection("CONNECTIONBROKEN");
		OperatorRequest stop = commands.stop(task.getId(), operator());
		instantAction();
		clock.advance(Duration.ofSeconds(5));
		ticker.tick();
		assertThat(result(stop)).isEqualTo(OperatorActionResult.NO_ACK);

		sendConnection("ONLINE");
		sendState("AUTO", orderOf(task, 1), "RUNNING");

		assertThat(instantAction().get("actions").get(0).get("actionType").asString()).isEqualTo("pause");
		assertThat(serverPause(task).getResult()).isEqualTo(OperatorActionResult.PENDING);
	}

	/** task-state.md 9장 7번 (2026-11-03 결정): 로봇이 재시작해 지시를 잃었으면 LOST 로 끝내고 새 지시로 재개한다 */
	@Test
	void resumeWhenRobotLostOrderSendsNewOrder() throws Exception {
		Task task = pausedTask();
		sendState("IDLE", null, null);

		OperatorRequest resume = commands.resume(task.getId(), operator());

		assertThat(resume.taskStatus()).isEqualTo(TaskStatus.RUNNING);
		assertThat(robot.nextInstantAction(QUIET)).as("resume 을 보내지 않는다").isNull();
		FakeRobot.Received order = robot.nextOrder(WAIT);
		assertThat(order).isNotNull();
		assertThat(order.json().get("orderId").asString()).isEqualTo(orderOf(task, 2));
		assertThat(order.json().get("steps").get(0).get("action").asString()).as("실행 중이던 단계부터")
			.isEqualTo("NAVIGATE");
		assertThat(orderStatus(task, 1)).isEqualTo(OrderStatus.LOST);
	}

	/** 리뷰 지적 (2026-11-03): 다시 연결된 로봇의 그 전 state 로 정하지 않는다. 새 state 가 오면 LOST 로 재개한다 */
	@Test
	void resumeRightAfterReconnectWaitsForNewState() throws Exception {
		Task task = pausedTask();
		sendConnection("CONNECTIONBROKEN");
		sendConnection("ONLINE");

		assertThatThrownBy(() -> commands.resume(task.getId(), operator())).isInstanceOf(TaskConflictException.class)
			.satisfies(e -> assertThat(((TaskConflictException) e).reason())
				.isEqualTo(TaskConflictException.Reason.ROBOT_OFFLINE));
		assertThat(robot.nextInstantAction(QUIET)).as("재시작 전 state 로 resume 을 보내지 않는다").isNull();

		sendState("IDLE", null, null);
		OperatorRequest resume = commands.resume(task.getId(), operator());

		assertThat(resume.taskStatus()).isEqualTo(TaskStatus.RUNNING);
		assertThat(orderStatus(task, 1)).isEqualTo(OrderStatus.LOST);
	}

	/** 결정 (2026-11-03): 운영자 pause 가 응답 없음인데 로봇이 계속 움직이면 한 번 더 보낸다. 서버 pause 의 응답 없음에는 다시 보내지 않는다 */
	@Test
	void unansweredOperatorPauseIsSentOnceMoreWhileRobotKeepsRunning() throws Exception {
		Task task = runningTask();
		OperatorRequest stop = commands.stop(task.getId(), operator());
		instantAction();
		clock.advance(Duration.ofSeconds(5));
		ticker.tick();
		assertThat(result(stop)).isEqualTo(OperatorActionResult.NO_ACK);

		JsonNode retry = instantAction();

		OperatorAction pause = serverPause(task);
		assertThat(retry.get("actions").get(0).get("actionId").asString())
			.isEqualTo(OperatorAction.actionId(pause.getId()));
		assertThat(operatorAction(stop).getRequestedBy().getGitlabUsername()).as("조작한 운영자")
			.isEqualTo(TestLogin.ADMIN);
		assertThat(pause.getRequestedBy()).as("서버가 보낸 pause 는 사람이 한 조작이 아니다").isNull();
		clock.advance(Duration.ofSeconds(5));
		ticker.tick();
		assertThat(serverPause(task).getResult()).isEqualTo(OperatorActionResult.NO_ACK);
		assertThat(robot.nextInstantAction(QUIET)).as("서버 pause 의 응답 없음으로는 다시 보내지 않는다").isNull();

		// 서버가 브로커에 다시 붙으면 retain 된 state 를 다시 받아 본다
		link.onConnected(true);

		assertThat(instantAction().get("actions").get(0).get("actionType").asString()).isEqualTo("pause");
	}

	/** 리뷰 지적 (2026-11-03): retain 으로 남은 끊긴 로봇의 state 로는 pause 를 보내지 않는다. 다시 붙으면 본다 */
	@Test
	void disconnectedRobotGetsServerPauseOnlyAfterComingBack() throws Exception {
		Task task = startTask(EQUIPMENT);
		sendConnection("ONLINE");
		clock.advance(Duration.ofSeconds(5));
		ticker.tick();
		sendConnection("CONNECTIONBROKEN");

		sendState("AUTO", orderOf(task, 1), "RUNNING");

		assertThat(robot.nextInstantAction(QUIET)).isNull();
		assertThat(taskService.history(task.getId()).getOperatorActions()).isEmpty();

		sendConnection("ONLINE");
		sendState("AUTO", orderOf(task, 1), "RUNNING");

		assertThat(instantAction().get("actions").get(0).get("actionType").asString()).isEqualTo("pause");
		assertThat(serverPause(task).getResult()).isEqualTo(OperatorActionResult.PENDING);
	}

	/** 결정 (2026-11-03): 로봇은 지시를 끝냈는데 결과(ORDER_FINISHED)를 못 받았으면 재개를 받지 않는다 */
	@Test
	void resumeWaitsForResultRobotAlreadyReported() {
		Task task = pausedTask();
		sendState("IDLE", orderOf(task, 1), "COMPLETED");

		assertThatThrownBy(() -> commands.resume(task.getId(), operator())).isInstanceOf(TaskConflictException.class)
			.satisfies(e -> assertThat(((TaskConflictException) e).reason())
				.isEqualTo(TaskConflictException.Reason.ORDER_RESULT_PENDING));
		assertThat(taskService.history(task.getId()).getOperatorActions()).as("중단만 남는다").hasSize(1);
		assertThat(orderStatus(task, 1)).isEqualTo(OrderStatus.ACCEPTED);
	}

	@Test
	void abortSendsNothingForOrderRobotLost() throws Exception {
		Task task = pausedTask();
		sendState("IDLE", null, null);

		OperatorRequest abort = commands.abort(task.getId(), operator());

		assertThat(abort.result()).isEqualTo(OperatorActionResult.NOT_SENT);
		assertThat(abort.taskStatus()).isEqualTo(TaskStatus.ABORTED);
		assertThat(robot.nextInstantAction(QUIET)).isNull();
		assertThat(orderStatus(task, 1)).isEqualTo(OrderStatus.LOST);
	}

	@Test
	void overdueActionAlreadyShownInStateUsesThatResult() {
		Task task = runningTask();
		OperatorRequest stop = commands.stop(task.getId(), operator());
		// 결과를 담은 state 를 받았지만 그때 반영하지 못한 경우 (처리 실패, 조작을 커밋하기 전에 받음)
		List<RobotState.ActionState> finished = List.of(
				new RobotState.ActionState(stop.actionId(), "pause", "FINISHED", null));
		store.updateState(ROBOT, new RobotState(ROBOT, 1L, "PAUSED", orderOf(task, 1), "PAUSED", null, null, null, null,
				null, List.of(), List.of(), finished, null), clock.instant());

		clock.advance(Duration.ofSeconds(5));
		ticker.tick();

		assertThat(result(stop)).isEqualTo(OperatorActionResult.ACCEPTED);
	}

	@Test
	void unknownOrRepeatedActionStatesAreIgnored() throws Exception {
		Task task = runningTask();
		OperatorRequest stop = commands.stop(task.getId(), operator());
		answer(stop, "PAUSED", "FINISHED", null);
		await().atMost(WAIT).until(() -> result(stop) == OperatorActionResult.ACCEPTED);

		long ts = robot.state("PAUSED", orderOf(task, 1), "PAUSED",
				List.of(action(stop.actionId(), "pause", "FAILED", "LATE"),
						action("ia-999999", "pause", "FINISHED", null), action("robot-own-1", "stop", "FINISHED", null)));
		awaitState(ts);

		assertThat(result(stop)).as("이미 응답한 조작은 바꾸지 않는다").isEqualTo(OperatorActionResult.ACCEPTED);
	}

	/** 연결된 로봇이 점검 지시를 실행 중인 작업 */
	private Task runningTask() {
		Task task = startTask(EQUIPMENT);
		sendConnection("ONLINE");
		sendState("AUTO", orderOf(task, 1), "RUNNING");
		await().atMost(WAIT)
			.until(() -> task(task.getId()).getLatestOrder().orElseThrow().getStatus() == OrderStatus.ACCEPTED);
		return task(task.getId());
	}

	/** 중단해서 로봇이 점검 지시를 일시정지한 작업 */
	private Task pausedTask() {
		Task task = runningTask();
		OperatorRequest stop = commands.stop(task.getId(), operator());
		try {
			instantAction();
		}
		catch (InterruptedException e) {
			throw new IllegalStateException(e);
		}
		answer(stop, "PAUSED", "FINISHED", null);
		await().atMost(WAIT).until(() -> result(stop) == OperatorActionResult.ACCEPTED);
		return task(task.getId());
	}

	/**
	 * 로봇이 그 즉시 명령의 결과를 state 로 알린다. 지시는 그 작업의 마지막 지시다.
	 *
	 * @param orderState 그 뒤 지시 상태. 모드는 PAUSED 면 PAUSED, IDLE 이면 IDLE, 나머지는 AUTO 로 보낸다
	 */
	private void answer(OperatorRequest request, String orderState, String status, String reason) {
		String mode = "PAUSED".equals(orderState) || "IDLE".equals(orderState) ? orderState : "AUTO";
		String orderId = task(request.taskId()).getLatestOrder().orElseThrow().getOrderId();
		awaitState(robot.state(mode, orderId, orderState,
				List.of(action(request.actionId(), request.instantAction(), status, reason))));
	}

	private JsonNode instantAction() throws InterruptedException {
		FakeRobot.Received received = robot.nextInstantAction(WAIT);
		assertThat(received).as("즉시 명령").isNotNull();
		// 브로커는 남은 만료 시간을 넘겨준다
		assertThat(received.message().getProperties().getMessageExpiryInterval()).as("만료 3초 (통신 규격 6.1)")
			.isBetween(1L, 3L);
		return received.json();
	}

	private OperatorActionResult result(OperatorRequest request) {
		return operatorAction(request).getResult();
	}

	private OperatorAction operatorAction(OperatorRequest request) {
		return taskService.history(request.taskId())
			.getOperatorActions()
			.stream()
			.filter(action -> action.getId() == request.operatorActionId())
			.findFirst()
			.orElseThrow();
	}

	/** 서버가 보낸 pause. 하나여야 한다 */
	private OperatorAction serverPause(Task task) {
		List<OperatorAction> pauses = taskService.history(task.getId())
			.getOperatorActions()
			.stream()
			.filter(action -> action.getSource() == OperatorActionSource.SERVER)
			.toList();
		assertThat(pauses).singleElement()
			.satisfies(pause -> assertThat(pause.getAction()).isEqualTo(OperatorActionType.STOP));
		return pauses.getFirst();
	}

	private OrderStatus orderStatus(Task task, int n) {
		return taskService.get(task.getId())
			.getOrders()
			.stream()
			.filter(order -> order.getOrderId().equals(orderOf(task, n)))
			.findFirst()
			.orElseThrow()
			.getStatus();
	}

	private static String orderOf(Task task, int n) {
		return "ord-" + task.getId() + "-" + n;
	}

}
