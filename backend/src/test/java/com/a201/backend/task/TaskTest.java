package com.a201.backend.task;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.tuple;

import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;

import com.a201.backend.task.BoltRegistry.Bolt;

/** 작업 상태 머신 단위 테스트. 전이도와 판정 규칙은 Docs/spec/task-state.md */
class TaskTest {

	private static final Instant T0 = Instant.parse("2026-10-29T01:00:00Z");

	private static final Instant T1 = Instant.parse("2026-10-29T01:00:05Z");

	private static final Instant T2 = Instant.parse("2026-10-29T01:00:10Z");

	private static final List<Bolt> BOLTS = List.of(new Bolt("b01", "HEX3"), new Bolt("b02", "SKT7"),
			new Bolt("b03", "PH2"));

	@Test
	void createdTaskIsPendingWithInspectionStepsOnly() {
		Task task = newTask();

		assertThat(task.getStatus()).isEqualTo(TaskStatus.PENDING);
		assertThat(task.getCreatedAt()).isEqualTo(T0);
		assertThat(task.getSteps()).extracting(TaskStep::getStep, TaskStep::getOrderType, TaskStep::getStatus)
				.containsExactly(
						tuple(StepType.NAVIGATE, OrderType.INSPECTION, StepStatus.PENDING),
						tuple(StepType.DOCK, OrderType.INSPECTION, StepStatus.PENDING),
						tuple(StepType.CHECK_BOLT, OrderType.INSPECTION, StepStatus.PENDING));
		assertThat(step(task, 1).getParams()).isEqualTo(Map.of("target", "eq-lin-01.dock"));
		assertThat(step(task, 2).getParams()).isEqualTo(Map.of("equipmentId", "eq-lin-01"));
		assertThat(step(task, 3).getParams())
				.isEqualTo(Map.of("boltIds", List.of("b01", "b02", "b03"), "method", "TORQUE_MARK"));
		assertThat(task.getBolts()).extracting(TaskBolt::getBoltId, TaskBolt::isRegistered, TaskBolt::getBitId)
				.containsExactly(tuple("b01", true, "HEX3"), tuple("b02", true, "SKT7"), tuple("b03", true, "PH2"));
		assertThat(task.getOrders()).isEmpty();
		assertThat(task.getStatusChanges()).singleElement()
				.satisfies(change -> assertThat(change.getToStatus()).isEqualTo(TaskStatus.PENDING));
	}

	@Test
	void startSendsInspectionOrder() {
		Task task = newTask();

		RobotOrder order = task.start(T1);

		assertThat(task.getStatus()).isEqualTo(TaskStatus.RUNNING);
		assertThat(task.getStartedAt()).isEqualTo(T1);
		assertThat(order.orderType()).isEqualTo(OrderType.INSPECTION);
		assertThat(order.orderId()).endsWith("-1");
		assertThat(order.equipmentId()).isEqualTo("eq-lin-01");
		assertThat(order.bitId()).isNull();
		assertThat(order.steps()).extracting(RobotOrder.Step::seq, RobotOrder.Step::action)
				.containsExactly(tuple(1, StepType.NAVIGATE), tuple(2, StepType.DOCK), tuple(3, StepType.CHECK_BOLT));
		assertThat(task.getOrders()).singleElement().satisfies(sent -> {
			assertThat(sent.getStatus()).isEqualTo(OrderStatus.SENT);
			assertThat(sent.getSentAt()).isEqualTo(T1);
		});
		assertThat(step(task, 1).getAttempts()).as("로봇이 시작하기 전에는 시도가 없다").isEmpty();
	}

	@Test
	void startIsRejectedUnlessPending() {
		Task task = newTask();
		task.start(T1);

		assertThatThrownBy(() -> task.start(T1)).isInstanceOf(InvalidTaskTransitionException.class);
	}

	@Test
	void looseBoltIsFastenedThenTaskCompletesAfterReturn() {
		Task task = newTask();

		RobotOrder maintenance = afterInspection(task, verdicts(RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK,
				RobotVerdict.OK));

		assertThat(task.getInspectionVerdict()).isEqualTo(InspectionVerdict.LOOSE);
		assertThat(maintenance.orderType()).isEqualTo(OrderType.MAINTENANCE);
		assertThat(maintenance.bitId()).isEqualTo("HEX3");
		assertThat(maintenance.steps()).extracting(RobotOrder.Step::action, RobotOrder.Step::params)
				.containsExactly(
						tuple(StepType.CHANGE_BIT, Map.of("bitId", "HEX3")),
						tuple(StepType.NAVIGATE, Map.of("target", "eq-lin-01.dock")),
						tuple(StepType.DOCK, Map.of("equipmentId", "eq-lin-01")),
						tuple(StepType.FASTEN, Map.of("boltIds", List.of("b01"), "bitId", "HEX3")),
						tuple(StepType.CHECK_BOLT, Map.of("boltIds", List.of("b01"), "method", "TORQUE_MARK")));

		task.acceptOrder(maintenance.orderId(), T1);
		succeedSteps(task, maintenance);
		task.recordFasten(maintenance.orderId(), new FastenReport("b01", "HEX3", 2.5f, "LOAD_SATURATED",
				FastenResult.OK), T1);
		task.recordInspection(maintenance.orderId(), inspected("b01", RobotVerdict.OK), T1);
		RobotOrder ret = next(task.finishOrder(maintenance.orderId(), completed(), T1));

		assertThat(bolt(task, "b01").getFastenResult()).isEqualTo(FastenResult.OK);
		assertThat(bolt(task, "b01").getRevolutions()).isEqualTo(2.5f);
		assertThat(bolt(task, "b01").getRecheckVerdict()).isEqualTo(RobotVerdict.OK);
		assertThat(bolt(task, "b01").getRobotVerdict()).as("점검 결과를 덮지 않는다")
				.isEqualTo(RobotVerdict.LOOSE_SUSPECTED);
		assertThat(ret.orderType()).isEqualTo(OrderType.RETURN);
		assertThat(ret.equipmentId()).isNull();
		assertThat(ret.steps()).extracting(RobotOrder.Step::action, RobotOrder.Step::params)
				.containsExactly(tuple(StepType.UNDOCK, Map.of()), tuple(StepType.NAVIGATE, Map.of("target", "home")));

		assertThat(complete(task, ret).nextOrder()).isEmpty();
		assertThat(task.getStatus()).isEqualTo(TaskStatus.COMPLETED);
		assertThat(task.getFinishedAt()).isEqualTo(T1);
		assertThat(task.getCurrentStepType()).as("모든 단계가 성공함").isNull();
	}

	@Test
	void looseBoltsWithDifferentBitsGetOneMaintenanceOrderEach() {
		Task task = newTask();

		RobotOrder first = afterInspection(task, verdicts(RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.LOOSE_SUSPECTED,
				RobotVerdict.OK));
		assertThat(first.bitId()).isEqualTo("HEX3");
		recheck(task, first, "b01", RobotVerdict.OK);
		RobotOrder second = next(complete(task, first));
		assertThat(second.orderType()).isEqualTo(OrderType.MAINTENANCE);
		assertThat(second.bitId()).isEqualTo("SKT7");
		assertThat(second.steps().getFirst().action()).as("정비 지시의 첫 단계는 비트 교체")
				.isEqualTo(StepType.CHANGE_BIT);
		recheck(task, second, "b02", RobotVerdict.OK);

		assertThat(next(complete(task, second)).orderType()).isEqualTo(OrderType.RETURN);
	}

	@Test
	@ExtendWith(OutputCaptureExtension.class)
	void onlyLastMaintenanceLogsSkippedBaselineCheck(CapturedOutput output) {
		Task task = newTask();
		RobotOrder first = afterInspection(task, verdicts(RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.LOOSE_SUSPECTED,
				RobotVerdict.OK));
		recheck(task, first, "b01", RobotVerdict.OK);
		RobotOrder second = next(complete(task, first));

		assertThat(output).as("비트가 남았으면 다음 정비 지시라 기준선을 볼 때가 아니다").doesNotContain("기준선 확인 생략");

		recheck(task, second, "b02", RobotVerdict.OK);
		assertThat(next(complete(task, second)).orderType()).isEqualTo(OrderType.RETURN);

		assertThat(output).as("판정 기준(D-4) 전에는 확인을 건너뛰고 로그를 남긴다 (task-state.md 7.3)")
				.contains("기준선 확인 생략").contains(second.orderId());
	}

	@Test
	void allBoltsOkIsDismissedOnlyAfterReturn() {
		Task task = newTask();

		RobotOrder ret = afterInspection(task, verdicts(RobotVerdict.OK, RobotVerdict.OK, RobotVerdict.OK));

		assertThat(task.getInspectionVerdict()).isEqualTo(InspectionVerdict.NO_ISSUE);
		assertThat(ret.orderType()).isEqualTo(OrderType.RETURN);
		assertThat(task.getStatus()).as("돌아오는 동안 다음 작업이 시작되지 않게 진행 중으로 둔다")
				.isEqualTo(TaskStatus.RUNNING);
		complete(task, ret);
		assertThat(task.getStatus()).isEqualTo(TaskStatus.DISMISSED);
	}

	@Test
	void unknownVerdictIsEscalatedAfterReturn() {
		assertEscalated(newTask(), verdicts(RobotVerdict.UNKNOWN, RobotVerdict.OK, RobotVerdict.OK));
	}

	@Test
	void missingResultIsEscalated() {
		assertEscalated(newTask(), Map.of("b01", RobotVerdict.LOOSE_SUSPECTED, "b02", RobotVerdict.OK));
	}

	@Test
	void unregisteredBoltIsEscalatedEvenIfOthersAreLoose() {
		Map<String, RobotVerdict> results = verdicts(RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK, RobotVerdict.OK);
		results.put("b99", RobotVerdict.OK);
		Task task = newTask();

		assertEscalated(task, results);
		assertThat(bolt(task, "b99").isRegistered()).isFalse();
	}

	@Test
	void looseBoltWithoutBitIsEscalated() {
		Task task = Task.create("mm-01", "eq-lin-01", null, List.of(new Bolt("b01", null), new Bolt("b02", "SKT7")),
				T0);

		assertEscalated(task, Map.of("b01", RobotVerdict.LOOSE_SUSPECTED, "b02", RobotVerdict.LOOSE_SUSPECTED));
	}

	@Test
	void equipmentWithoutBoltsIsEscalated() {
		Task task = Task.create("mm-01", "eq-unknown", null, List.of(), T0);
		assertThat(step(task, 3).getParams()).containsEntry("boltIds", List.of());

		assertEscalated(task, Map.of());
	}

	@Test
	void stepFailureAloneDoesNotHaltUntilOrderFinishes() {
		Task task = newTask();
		RobotOrder order = task.start(T0);
		task.recordStepStarted(order.orderId(), 1, StepType.NAVIGATE, T1, T1);

		EventHandling failed = task.recordStepFinished(order.orderId(),
				failed(1, StepType.NAVIGATE, FailureCode.NAV_FAILED), T1);

		assertThat(failed.kind()).isEqualTo(EventHandling.Kind.APPLIED);
		assertThat(task.getStatus()).isEqualTo(TaskStatus.RUNNING);
		assertThat(step(task, 1).getStatus()).isEqualTo(StepStatus.FAILED);

		task.finishOrder(order.orderId(), new OrderReport(OrderResult.FAILED, 1, FailureCode.NAV_FAILED), T2);

		assertThat(task.getStatus()).isEqualTo(TaskStatus.HALTED);
		assertThat(task.getHaltReason()).isEqualTo(FailureCode.NAV_FAILED);
		assertThat(task.getOrders().getFirst().getStatus()).isEqualTo(OrderStatus.FAILED);
		assertThat(task.getOrders().getFirst().getFailureCode()).isEqualTo(FailureCode.NAV_FAILED);
	}

	@Test
	void failureWithoutCodeHaltsWithInternalError() {
		Task task = newTask();
		RobotOrder order = task.start(T0);

		task.recordStepFinished(order.orderId(),
				new StepReport(1, StepType.NAVIGATE, StepOutcome.FAILED, 0, null, null, T0, T1, null), T1);
		task.finishOrder(order.orderId(), new OrderReport(OrderResult.FAILED, 1, null), T1);

		assertThat(step(task, 1).getAttempts().getFirst().getFailureCode()).isEqualTo(FailureCode.INTERNAL_ERROR);
		assertThat(task.getHaltReason()).as("형식이 틀린 실패도 멈춘다 (task-state.md 6장)")
				.isEqualTo(FailureCode.INTERNAL_ERROR);
	}

	@Test
	void cancelNotSentByServerHalts() {
		Task task = newTask();
		RobotOrder order = task.start(T0);

		task.finishOrder(order.orderId(), new OrderReport(OrderResult.CANCELLED, null, null), T1);

		assertThat(task.getStatus()).isEqualTo(TaskStatus.HALTED);
		assertThat(task.getHaltReason()).isEqualTo(FailureCode.INTERNAL_ERROR);
	}

	@Test
	void resumeAfterFailureResendsFromFailedStepAndKeepsEarlierAttempt() {
		Task task = newTask();
		RobotOrder order = task.start(T0);
		task.acceptOrder(order.orderId(), T0);
		succeed(task, order, 1);
		task.recordStepStarted(order.orderId(), 2, StepType.DOCK, T1, T1);
		task.recordStepFinished(order.orderId(), failed(2, StepType.DOCK, FailureCode.DOCK_FAILED), T1);
		task.finishOrder(order.orderId(), new OrderReport(OrderResult.FAILED, 2, FailureCode.DOCK_FAILED), T1);

		RobotOrder retry = task.resume(T2).orElseThrow();

		assertThat(task.getStatus()).isEqualTo(TaskStatus.RUNNING);
		assertThat(task.getHaltReason()).isNull();
		assertThat(retry.orderId()).isNotEqualTo(order.orderId());
		assertThat(retry.steps()).extracting(RobotOrder.Step::seq, RobotOrder.Step::action)
				.containsExactly(tuple(1, StepType.DOCK), tuple(2, StepType.CHECK_BOLT));

		task.recordStepStarted(retry.orderId(), 1, StepType.DOCK, T2, T2);
		assertThat(step(task, 2).getAttempts()).extracting(TaskStepAttempt::getAttempt,
				TaskStepAttempt::getFailureCode, TaskStepAttempt::getOrderId)
				.containsExactly(tuple(1, FailureCode.DOCK_FAILED, order.orderId()), tuple(2, null, retry.orderId()));
	}

	@Test
	void resumeAfterMaintenanceFailureResendsFromBitChange() {
		Task task = newTask();
		RobotOrder maintenance = afterInspection(task, verdicts(RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK,
				RobotVerdict.OK));
		task.acceptOrder(maintenance.orderId(), T1);
		for (int seq = 1; seq <= 3; seq++) {
			succeed(task, maintenance, seq);
		}
		task.recordStepFinished(maintenance.orderId(), failed(4, StepType.FASTEN, FailureCode.FASTEN_FAILED), T1);
		task.finishOrder(maintenance.orderId(), new OrderReport(OrderResult.FAILED, 4, FailureCode.FASTEN_FAILED),
				T1);

		RobotOrder retry = task.resume(T2).orElseThrow();

		assertThat(retry.orderType()).isEqualTo(OrderType.MAINTENANCE);
		assertThat(retry.bitId()).isEqualTo("HEX3");
		assertThat(retry.steps()).extracting(RobotOrder.Step::action)
				.containsExactly(StepType.CHANGE_BIT, StepType.NAVIGATE, StepType.DOCK, StepType.FASTEN,
						StepType.CHECK_BOLT);
	}

	@Test
	void rejectedOrderHalts() {
		Task task = newTask();
		RobotOrder order = task.start(T0);

		EventHandling rejected = task.rejectOrder(order.orderId(), "BUSY", T1);

		assertThat(rejected.kind()).isEqualTo(EventHandling.Kind.APPLIED);
		assertThat(task.getStatus()).isEqualTo(TaskStatus.HALTED);
		assertThat(task.getHaltReason()).isEqualTo(FailureCode.ORDER_REJECTED);
		assertThat(task.getOrders().getFirst().getStatus()).isEqualTo(OrderStatus.REJECTED);
		assertThat(task.getOrders().getFirst().getRejectReason()).isEqualTo("BUSY");
		assertThat(task.resume(T2)).as("다시 보낸다").hasValueSatisfying(retry ->
				assertThat(retry.steps().getFirst().action()).isEqualTo(StepType.NAVIGATE));
	}

	@Test
	void noResponseHaltsAndLateAcceptanceIsOnlyRecorded() {
		Task task = newTask();
		RobotOrder order = task.start(T0);

		task.markNoResponse(order.orderId(), T1);
		assertThat(task.getStatus()).isEqualTo(TaskStatus.HALTED);
		assertThat(task.getHaltReason()).isEqualTo(FailureCode.NO_RESPONSE);
		assertThat(task.getOrders().getFirst().getStatus()).isEqualTo(OrderStatus.NO_RESPONSE);

		EventHandling late = task.acceptOrder(order.orderId(), T2);

		assertThat(late.kind()).isEqualTo(EventHandling.Kind.RECORDED_ONLY);
		assertThat(task.getStatus()).as("어긋난 상태는 통신 규격 6.4 대로 바깥에서 맞춘다").isEqualTo(TaskStatus.HALTED);
		assertThat(task.getOrders().getFirst().getStatus()).isEqualTo(OrderStatus.ACCEPTED);
		assertThat(task.resume(T2)).as("살아 있는 지시를 이어 가므로 새 지시가 없다").isEmpty();
		assertThat(task.getOrders()).hasSize(1);
	}

	@Test
	void pausedOrderResumesWithoutNewOrder() {
		Task task = newTask();
		RobotOrder order = task.start(T0);
		task.acceptOrder(order.orderId(), T0);
		task.recordStepStarted(order.orderId(), 1, StepType.NAVIGATE, T0, T0);

		task.halt(FailureCode.STOP_REQUESTED, T1);

		assertThat(task.getStatus()).isEqualTo(TaskStatus.HALTED);
		assertThat(step(task, 1).getStatus()).isEqualTo(StepStatus.STOPPED);
		TaskStepAttempt stopped = step(task, 1).getAttempts().getFirst();
		assertThat(stopped.getHaltReason()).isEqualTo(FailureCode.STOP_REQUESTED);
		assertThat(stopped.getHaltedAt()).as("멈춘 시각 (NFR-02)").isEqualTo(T1);

		assertThat(task.resume(T2)).isEmpty();
		assertThat(task.getStatus()).isEqualTo(TaskStatus.RUNNING);
		assertThat(task.getOrders()).hasSize(1);
		assertThat(stopped.getHaltReason()).as("재개한 뒤에도 이력에 남는다").isEqualTo(FailureCode.STOP_REQUESTED);
	}

	@Test
	void orderFinishedWhileHaltedIsJudgedOnResume() {
		Task task = newTask();
		RobotOrder order = task.start(T0);
		task.acceptOrder(order.orderId(), T0);
		task.halt(FailureCode.STOP_REQUESTED, T1);

		succeedSteps(task, order);
		inspectAll(task, order, verdicts(RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK, RobotVerdict.OK));
		EventHandling finished = task.finishOrder(order.orderId(), completed(), T1);

		assertThat(finished.kind()).isEqualTo(EventHandling.Kind.RECORDED_ONLY);
		assertThat(task.getStatus()).isEqualTo(TaskStatus.HALTED);
		assertThat(task.getInspectionVerdict()).as("판정은 재개할 때 한다").isNull();
		assertThat(task.getOrders().getFirst().getStatus()).isEqualTo(OrderStatus.COMPLETED);

		RobotOrder maintenance = task.resume(T2).orElseThrow();

		assertThat(task.getInspectionVerdict()).isEqualTo(InspectionVerdict.LOOSE);
		assertThat(maintenance.orderType()).isEqualTo(OrderType.MAINTENANCE);
	}

	@Test
	void failedRecheckHaltsAndResumeResendsSameMaintenance() {
		Task task = newTask();
		RobotOrder maintenance = afterInspection(task, verdicts(RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK,
				RobotVerdict.OK));
		recheck(task, maintenance, "b01", RobotVerdict.LOOSE_SUSPECTED);

		assertThat(complete(task, maintenance).nextOrder()).isEmpty();
		assertThat(task.getStatus()).isEqualTo(TaskStatus.HALTED);
		assertThat(task.getHaltReason()).isEqualTo(FailureCode.BOLT_CHECK_FAILED);

		RobotOrder again = task.resume(T2).orElseThrow();

		assertThat(again.orderType()).isEqualTo(OrderType.MAINTENANCE);
		assertThat(again.steps().getFirst().action()).isEqualTo(StepType.CHANGE_BIT);
		assertThat(bolt(task, "b01").getRecheckVerdict()).as("지난 확인 결과로 판단하지 않는다").isNull();
		recheck(task, again, "b01", RobotVerdict.OK);
		assertThat(next(complete(task, again)).orderType()).isEqualTo(OrderType.RETURN);
	}

	@Test
	void unknownMismatchedOrDuplicateReportsAreIgnored() {
		Task task = newTask();
		assertThat(task.acceptOrder("ord-x-1", T1).kind()).as("시작 전").isEqualTo(EventHandling.Kind.IGNORED);

		RobotOrder order = task.start(T0);
		String id = order.orderId();
		assertThat(task.acceptOrder("ord-x-1", T1).kind()).as("모르는 지시").isEqualTo(EventHandling.Kind.IGNORED);
		assertThat(task.recordStepStarted(id, 4, StepType.NAVIGATE, T1, T1).kind()).as("지시 밖 단계")
				.isEqualTo(EventHandling.Kind.IGNORED);
		assertThat(task.recordStepStarted(id, 1, StepType.DOCK, T1, T1).kind()).as("다른 단계 종류")
				.isEqualTo(EventHandling.Kind.IGNORED);
		assertThat(task.recordStepFinished(id, succeeded(1, StepType.DOCK), T1).kind())
				.as("다른 단계").isEqualTo(EventHandling.Kind.IGNORED);
		assertThat(task.recordFasten(id, new FastenReport("b01", "HEX3", 1f, null, FastenResult.OK), T1).kind())
				.as("점검 지시의 체결 결과").isEqualTo(EventHandling.Kind.IGNORED);

		assertThat(task.acceptOrder(id, T1).kind()).isEqualTo(EventHandling.Kind.APPLIED);
		assertThat(task.acceptOrder(id, T1).kind()).as("이미 수락").isEqualTo(EventHandling.Kind.IGNORED);
		succeed(task, order, 1);
		assertThat(task.recordStepFinished(id, succeeded(1, StepType.NAVIGATE), T1).kind())
				.as("이미 반영한 결과").isEqualTo(EventHandling.Kind.IGNORED);
		assertThat(step(task, 1).getAttempts()).hasSize(1);

		task.finishOrder(id, new OrderReport(OrderResult.FAILED, 2, FailureCode.DOCK_FAILED), T1);
		assertThat(task.finishOrder(id, completed(), T1).kind()).as("이미 끝난 지시")
				.isEqualTo(EventHandling.Kind.IGNORED);
		assertThat(task.getHaltReason()).isEqualTo(FailureCode.DOCK_FAILED);
	}

	@Test
	void stepFinishWithoutStartOpensAttempt() {
		Task task = newTask();
		RobotOrder order = task.start(T0);

		task.recordStepFinished(order.orderId(), succeeded(1, StepType.NAVIGATE), T1);

		assertThat(step(task, 1).getStatus()).isEqualTo(StepStatus.SUCCEEDED);
		assertThat(step(task, 1).getAttempts()).singleElement().satisfies(attempt -> {
			assertThat(attempt.getAttempt()).isEqualTo(1);
			assertThat(attempt.getStartedAt()).isEqualTo(T0);
			assertThat(attempt.getReceivedAt()).isEqualTo(T1);
		});
	}

	@Test
	void haltIsRejectedUnlessRunningAndChangesNothing() {
		Task task = newTask();

		assertThatThrownBy(() -> task.halt(FailureCode.STOP_REQUESTED, T1))
				.isInstanceOf(InvalidTaskTransitionException.class);
		assertThat(task.getStatus()).isEqualTo(TaskStatus.PENDING);
		assertThat(task.getHaltReason()).isNull();
		assertThat(task.getStatusChanges()).hasSize(1);
	}

	@Test
	void abortIsAllowedOnlyBeforeStartOrWhileHalted() {
		Task pending = newTask();
		pending.abort(T1);
		assertThat(pending.getStatus()).isEqualTo(TaskStatus.ABORTED);
		assertThat(pending.getFinishedAt()).isEqualTo(T1);

		Task running = newTask();
		RobotOrder order = running.start(T0);
		running.acceptOrder(order.orderId(), T0);
		assertThatThrownBy(() -> running.abort(T1)).isInstanceOf(InvalidTaskTransitionException.class);
		assertThat(running.getStatus()).isEqualTo(TaskStatus.RUNNING);

		running.halt(FailureCode.STOP_REQUESTED, T1);
		assertThat(running.getLatestOrder()).hasValueSatisfying(latest ->
				assertThat(latest.getStatus()).as("부른 쪽이 cancel 을 보낼 지시").isEqualTo(OrderStatus.ACCEPTED));
		running.abort(T1);
		assertThat(running.getStatus()).isEqualTo(TaskStatus.ABORTED);
		assertThat(running.getHaltReason()).as("멈춘 이유는 이력으로 남긴다").isEqualTo(FailureCode.STOP_REQUESTED);

		EventHandling cancelled = running.finishOrder(order.orderId(),
				new OrderReport(OrderResult.CANCELLED, null, null), T2);
		assertThat(cancelled.kind()).as("종료 뒤 온 취소는 기록만").isEqualTo(EventHandling.Kind.RECORDED_ONLY);
		assertThat(running.getOrders().getFirst().getStatus()).isEqualTo(OrderStatus.CANCELLED);
	}

	/** task-state.md 9장 9번: 복귀 지시만 남았을 때 종료하면 복귀가 끝났을 때와 같은 상태로 끝난다 */
	@Test
	void abortWhileOnlyReturnIsLeftEndsByVerdict() {
		Task undetermined = newTask();
		haltDuringReturn(undetermined, afterInspection(undetermined,
				verdicts(RobotVerdict.UNKNOWN, RobotVerdict.OK, RobotVerdict.OK)));
		undetermined.abort(T2);
		assertThat(undetermined.getStatus()).as("판정 불가는 점검 요청으로 남는다 (FR-04)").isEqualTo(TaskStatus.ESCALATED);
		assertThat(undetermined.getFinishedAt()).isEqualTo(T2);
		assertThat(undetermined.getHaltReason()).as("멈춘 이유는 이력으로 남긴다").isEqualTo(FailureCode.NAV_FAILED);
		assertThat(undetermined.getStatusChanges()).last().satisfies(change -> {
			assertThat(change.getFromStatus()).isEqualTo(TaskStatus.HALTED);
			assertThat(change.getToStatus()).isEqualTo(TaskStatus.ESCALATED);
		});
		undetermined.resolveInspection("현장 확인", null, T2);
		assertThat(undetermined.getInspectionResolution()).as("점검 요청 처리도 받는다").isNotNull();

		Task noIssue = newTask();
		haltDuringReturn(noIssue, afterInspection(noIssue, verdicts(RobotVerdict.OK, RobotVerdict.OK, RobotVerdict.OK)));
		noIssue.abort(T2);
		assertThat(noIssue.getStatus()).as("이상 없음은 오경보로 남는다").isEqualTo(TaskStatus.DISMISSED);

		Task loose = newTask();
		RobotOrder maintenance = afterInspection(loose,
				verdicts(RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK, RobotVerdict.OK));
		recheck(loose, maintenance, "b01", RobotVerdict.OK);
		haltDuringReturn(loose, next(loose.finishOrder(maintenance.orderId(), completed(), T1)));
		loose.abort(T2);
		assertThat(loose.getStatus()).as("정비를 마쳤으면 완료다").isEqualTo(TaskStatus.COMPLETED);
		loose.review(true, "마킹 일치", null, T2);
		assertThat(loose.getReview()).as("결과 확인도 받는다 (FR-19)").isNotNull();
	}

	/** 복귀 전에 멈춘 작업은 판정이 있어도 종료하면 ABORTED 다. 복귀 중이라도 진행 중이면 종료할 수 없다 */
	@Test
	void abortBeforeReturnOrWhileRunningKeepsOldRule() {
		Task maintaining = newTask();
		RobotOrder maintenance = afterInspection(maintaining,
				verdicts(RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK, RobotVerdict.OK));
		maintaining.acceptOrder(maintenance.orderId(), T1);
		maintaining.finishOrder(maintenance.orderId(),
				new OrderReport(OrderResult.FAILED, maintenance.steps().getFirst().seq(), FailureCode.BIT_CHANGE_FAILED), T1);
		assertThat(maintaining.getInspectionVerdict()).isEqualTo(InspectionVerdict.LOOSE);
		maintaining.abort(T2);
		assertThat(maintaining.getStatus()).as("정비가 끝나지 않았다").isEqualTo(TaskStatus.ABORTED);

		Task inspecting = newTask();
		RobotOrder inspection = inspecting.start(T0);
		inspecting.acceptOrder(inspection.orderId(), T0);
		inspecting.halt(FailureCode.STOP_REQUESTED, T1);
		inspecting.abort(T2);
		assertThat(inspecting.getStatus()).as("판정 전").isEqualTo(TaskStatus.ABORTED);

		Task returning = newTask();
		RobotOrder ret = afterInspection(returning, verdicts(RobotVerdict.OK, RobotVerdict.OK, RobotVerdict.OK));
		returning.acceptOrder(ret.orderId(), T1);
		assertThatThrownBy(() -> returning.abort(T2)).as("복귀 중이어도 진행 중이면 종료할 수 없다")
			.isInstanceOf(InvalidTaskTransitionException.class);
		assertThat(returning.getStatus()).isEqualTo(TaskStatus.RUNNING);
		assertThat(returning.getFinishedAt()).isNull();
	}

	@Test
	void finishedTaskRejectsEveryOperation() {
		Task task = newTask();
		complete(task, afterInspection(task, verdicts(RobotVerdict.OK, RobotVerdict.OK, RobotVerdict.OK)));

		assertThatThrownBy(() -> task.start(T1)).isInstanceOf(InvalidTaskTransitionException.class);
		assertThatThrownBy(() -> task.resume(T1)).isInstanceOf(InvalidTaskTransitionException.class);
		assertThatThrownBy(() -> task.abort(T1)).isInstanceOf(InvalidTaskTransitionException.class);
		assertThatThrownBy(() -> task.halt(FailureCode.STOP_REQUESTED, T1))
				.isInstanceOf(InvalidTaskTransitionException.class);
		assertThat(task.getStatus()).isEqualTo(TaskStatus.DISMISSED);
	}

	@Test
	void everyTransitionIsRecordedInOrder() {
		Task task = newTask();
		RobotOrder order = task.start(T1);
		task.rejectOrder(order.orderId(), "MODE", T2);
		task.resume(T2);
		task.halt(FailureCode.STOP_REQUESTED, T2);
		task.abort(T2);

		assertThat(task.getStatusChanges()).extracting(TaskStatusChange::getChangedAt,
				TaskStatusChange::getFromStatus, TaskStatusChange::getToStatus, TaskStatusChange::getReason)
				.containsExactly(
						tuple(T0, null, TaskStatus.PENDING, null),
						tuple(T1, TaskStatus.PENDING, TaskStatus.RUNNING, null),
						tuple(T2, TaskStatus.RUNNING, TaskStatus.HALTED, FailureCode.ORDER_REJECTED),
						tuple(T2, TaskStatus.HALTED, TaskStatus.RUNNING, null),
						tuple(T2, TaskStatus.RUNNING, TaskStatus.HALTED, FailureCode.STOP_REQUESTED),
						tuple(T2, TaskStatus.HALTED, TaskStatus.ABORTED, null));
	}

	@Test
	void reportsNormalizeFailureCodes() {
		assertThat(new StepReport(1, StepType.DOCK, StepOutcome.SUCCEEDED, 0, FailureCode.DOCK_FAILED, null, null,
				null, null).failureCode()).as("성공이면 실패 코드를 버린다").isNull();
		assertThat(new OrderReport(OrderResult.COMPLETED, null, FailureCode.NAV_FAILED).failureCode()).isNull();
		assertThatThrownBy(() -> new StepReport(0, StepType.DOCK, StepOutcome.SUCCEEDED, 0, null, null, null, null,
				null)).isInstanceOf(IllegalArgumentException.class);
		assertThatThrownBy(() -> new InspectionReport(" ", TorqueMark.ALIGNED, RobotVerdict.OK, null))
				.isInstanceOf(IllegalArgumentException.class);
		assertThatThrownBy(() -> new FastenReport("b01", "HEX3", null, null, null))
				.isInstanceOf(NullPointerException.class);
	}

	@Test
	void rejectedResendAfterFailedRecheckStillResendsMaintenance() {
		Task task = newTask();
		RobotOrder first = afterInspection(task, verdicts(RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK,
				RobotVerdict.OK));
		recheck(task, first, "b01", RobotVerdict.LOOSE_SUSPECTED);
		complete(task, first);
		assertThat(task.getHaltReason()).isEqualTo(FailureCode.BOLT_CHECK_FAILED);

		RobotOrder again = task.resume(T2).orElseThrow();
		assertThat(task.getSteps()).filteredOn(step -> step.getOrderType() == OrderType.MAINTENANCE)
				.extracting(TaskStep::getStatus).as("다시 보낸 단계는 이 지시의 진행을 새로 따른다")
				.containsOnly(StepStatus.PENDING);
		task.rejectOrder(again.orderId(), "BUSY", T2);

		RobotOrder retry = task.resume(T2).orElseThrow();

		assertThat(retry.orderType()).as("확인하지 못한 볼트를 두고 복귀하지 않는다").isEqualTo(OrderType.MAINTENANCE);
		assertThat(retry.steps().getFirst().action()).isEqualTo(StepType.CHANGE_BIT);
	}

	@Test
	void lateReportFromOlderOrderOnlyRecordsItsAttempt() {
		Task task = newTask();
		RobotOrder first = task.start(T0);
		task.acceptOrder(first.orderId(), T0);
		succeed(task, first, 1);
		task.recordStepStarted(first.orderId(), 2, StepType.DOCK, T0, T0);
		// 단계 끝 보고보다 지시 끝 보고가 먼저 왔다
		task.finishOrder(first.orderId(), new OrderReport(OrderResult.FAILED, 2, FailureCode.DOCK_FAILED), T1);
		RobotOrder retry = task.resume(T1).orElseThrow();
		task.recordStepStarted(retry.orderId(), 1, StepType.DOCK, T1, T1);

		EventHandling late = task.recordStepFinished(first.orderId(), failed(2, StepType.DOCK, FailureCode.DOCK_FAILED),
				T2);

		assertThat(late.kind()).isEqualTo(EventHandling.Kind.RECORDED_ONLY);
		assertThat(step(task, 2).getStatus()).as("지난 지시의 보고가 진행 중인 단계를 바꾸지 않는다")
				.isEqualTo(StepStatus.RUNNING);
		assertThat(step(task, 2).getAttempts()).extracting(TaskStepAttempt::getOrderId, TaskStepAttempt::getOutcome)
				.containsExactly(tuple(first.orderId(), StepOutcome.FAILED), tuple(retry.orderId(), null));

		task.recordStepFinished(retry.orderId(), succeeded(1, StepType.DOCK), T2);

		assertThat(step(task, 2).getStatus()).isEqualTo(StepStatus.SUCCEEDED);
		assertThat(step(task, 2).getAttempts()).as("시도를 더 열지 않고 이 지시의 시도에 남긴다").hasSize(2)
				.last().satisfies(attempt -> assertThat(attempt.getOutcome()).isEqualTo(StepOutcome.SUCCEEDED));
	}

	@Test
	void duplicateStepStartIsIgnoredButRestartAfterPauseIsNewAttempt() {
		Task task = newTask();
		RobotOrder order = task.start(T0);
		task.recordStepStarted(order.orderId(), 1, StepType.NAVIGATE, T0, T0);

		assertThat(task.recordStepStarted(order.orderId(), 1, StepType.NAVIGATE, T0, T1).kind()).as("중복 보고")
				.isEqualTo(EventHandling.Kind.IGNORED);
		assertThat(step(task, 1).getAttempts()).hasSize(1);

		task.halt(FailureCode.STOP_REQUESTED, T1);
		task.resume(T2);
		task.recordStepStarted(order.orderId(), 1, StepType.NAVIGATE, T2, T2);

		assertThat(step(task, 1).getAttempts()).as("일시정지 뒤 다시 시작").hasSize(2);
		assertThat(step(task, 1).getStatus()).isEqualTo(StepStatus.RUNNING);
	}

	@Test
	void haltMarksRunningStepOfLatestOrderNotStepMissingItsReport() {
		Task task = newTask();
		RobotOrder maintenance = afterInspection(task, verdicts(RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK,
				RobotVerdict.OK));
		task.acceptOrder(maintenance.orderId(), T1);
		for (int seq = 1; seq <= 4; seq++) {
			succeed(task, maintenance, seq);
		}
		// 정비 뒤 CHECK_BOLT 는 시작만 보고되고 끝 보고가 빠졌다
		task.recordStepStarted(maintenance.orderId(), 5, StepType.CHECK_BOLT, T1, T1);
		task.recordInspection(maintenance.orderId(), inspected("b01", RobotVerdict.OK), T1);
		RobotOrder ret = next(task.finishOrder(maintenance.orderId(), completed(), T1));
		task.recordStepStarted(ret.orderId(), 1, StepType.UNDOCK, T2, T2);

		assertThat(task.getCurrentStepType()).isEqualTo(StepType.UNDOCK);
		task.halt(FailureCode.STOP_REQUESTED, T2);

		TaskStep undock = task.getSteps().stream().filter(step -> step.getStep() == StepType.UNDOCK).findFirst()
				.orElseThrow();
		assertThat(undock.getAttempts().getFirst().getHaltReason()).isEqualTo(FailureCode.STOP_REQUESTED);
		assertThat(step(task, 8).getAttempts().getFirst().getHaltReason()).as("지난 지시의 CHECK_BOLT").isNull();
	}

	@Test
	void stepReportCountsAsAcceptance() {
		Task task = newTask();
		RobotOrder order = task.start(T0);

		task.recordStepStarted(order.orderId(), 1, StepType.NAVIGATE, T0, T1);

		assertThat(task.getOrders().getFirst().getStatus()).isEqualTo(OrderStatus.ACCEPTED);
		assertThat(task.getOrders().getFirst().getAcceptedAt()).isEqualTo(T1);
		assertThat(task.markNoResponse(order.orderId(), T2).kind()).as("움직이는 지시를 응답 없음으로 멈추지 않는다")
				.isEqualTo(EventHandling.Kind.IGNORED);
		assertThat(task.getStatus()).isEqualTo(TaskStatus.RUNNING);
	}

	@Test
	void heldFinishCountsAsAcceptance() {
		Task task = newTask();
		RobotOrder order = task.start(T0);

		assertThat(task.recordFinishHeld(order.orderId(), T1).kind()).isEqualTo(EventHandling.Kind.APPLIED);

		assertThat(task.getOrders().getFirst().getStatus()).isEqualTo(OrderStatus.ACCEPTED);
		assertThat(task.getOrders().getFirst().getAcceptedAt()).isEqualTo(T1);
		assertThat(task.markNoResponse(order.orderId(), T2).kind()).as("끝난 지시를 응답 없음으로 멈추지 않는다")
				.isEqualTo(EventHandling.Kind.IGNORED);
		assertThat(task.getStatus()).isEqualTo(TaskStatus.RUNNING);
		assertThat(task.recordFinishHeld("ord-unknown-1", T2).kind()).isEqualTo(EventHandling.Kind.IGNORED);
	}

	/** 통신 규격 6.4: 로봇은 지시를 끝냈다고 알리는데 끝 보고가 오지 않으면 표시만 한다 */
	@Test
	void overdueOrderResultIsFlaggedWithoutChangingTaskOrOrder() {
		Task task = newTask();
		RobotOrder order = task.start(T0);
		task.acceptOrder(order.orderId(), T0);

		assertThat(task.markOrderResultOverdue(order.orderId(), T1)).as("로봇이 끝냈다고 알리기 전에는 표시하지 않는다").isFalse();
		assertThat(task.noteOrderFinishSeen(order.orderId(), T1)).isTrue();
		assertThat(task.noteOrderFinishSeen(order.orderId(), T2)).as("처음 본 때만 남긴다").isFalse();
		assertThat(task.isOrderResultOverdue()).as("기다리는 동안").isFalse();

		assertThat(task.markOrderResultOverdue(order.orderId(), T2)).isTrue();

		assertThat(task.isOrderResultOverdue()).isTrue();
		assertThat(task.getStatus()).isEqualTo(TaskStatus.RUNNING);
		TaskOrder sent = task.getOrders().getFirst();
		assertThat(sent.getStatus()).isEqualTo(OrderStatus.ACCEPTED);
		assertThat(sent.getFinishSeenAt()).isEqualTo(T1);
		assertThat(sent.getResultOverdueAt()).isEqualTo(T2);
		assertThat(task.markOrderResultOverdue(order.orderId(), T2)).as("한 번만 표시한다").isFalse();
		assertThat(task.noteOrderFinishSeen("ord-unknown-1", T2)).isFalse();
		assertThat(task.markOrderResultOverdue("ord-unknown-1", T2)).isFalse();
	}

	@Test
	void lateOrderResultClearsOverdueFlagAndIsJudgedAsUsual() {
		Task task = newTask();
		RobotOrder order = task.start(T0);
		task.acceptOrder(order.orderId(), T0);
		succeedSteps(task, order);
		task.noteOrderFinishSeen(order.orderId(), T1);
		task.markOrderResultOverdue(order.orderId(), T2);

		RobotOrder ret = next(task.finishOrder(order.orderId(), completed(), T2));

		assertThat(task.isOrderResultOverdue()).isFalse();
		assertThat(ret.orderType()).as("확인 결과가 없어 판정 불가 → 복귀").isEqualTo(OrderType.RETURN);
		assertThat(task.getOrders().getFirst().getResultOverdueAt()).as("표시했던 시각은 남는다").isEqualTo(T2);
		assertThat(task.markOrderResultOverdue(order.orderId(), T2)).as("끝난 지시는 다시 표시하지 않는다").isFalse();
		assertThat(task.noteOrderFinishSeen(order.orderId(), T2)).isFalse();
	}

	@Test
	void orderResultOverdueFlagIsOnlyForLatestAliveOrderOfUnfinishedTask() {
		Task finished = newTask();
		RobotOrder done = finished.start(T0);
		finished.finishOrder(done.orderId(), completed(), T1);
		assertThat(finished.noteOrderFinishSeen(done.orderId(), T2)).as("끝 보고가 먼저 온 지시").isFalse();

		Task halted = newTask();
		RobotOrder paused = halted.start(T0);
		halted.acceptOrder(paused.orderId(), T0);
		halted.requestStop(T1);
		halted.noteOrderFinishSeen(paused.orderId(), T1);
		assertThat(halted.markOrderResultOverdue(paused.orderId(), T2)).as("멈춘 작업에도 표시한다").isTrue();
		assertThat(halted.getStatus()).isEqualTo(TaskStatus.HALTED);
		assertThat(halted.isOrderResultOverdue()).isTrue();

		// 로봇이 끝낸 지시에는 cancel 을 보내지 않아, 종료한 작업에 지시가 살아 있는 채로 남는다
		halted.requestAbort(new RobotView(true, true, paused.orderId(), "COMPLETED"), T2);
		assertThat(halted.getStatus()).isEqualTo(TaskStatus.ABORTED);
		assertThat(halted.getOrders().getFirst().getStatus()).isEqualTo(OrderStatus.ACCEPTED);
		assertThat(halted.isOrderResultOverdue()).as("작업이 끝나면 꺼진다").isFalse();

		Task aborted = newTask();
		RobotOrder left = aborted.start(T0);
		aborted.acceptOrder(left.orderId(), T0);
		aborted.requestStop(T1);
		aborted.noteOrderFinishSeen(left.orderId(), T1);
		aborted.requestAbort(new RobotView(true, true, left.orderId(), "COMPLETED"), T2);
		assertThat(aborted.markOrderResultOverdue(left.orderId(), T2)).as("끝난 작업에는 표시하지 않는다").isFalse();
	}

	@Test
	void orderFinishedCountsAsAcceptanceWhenNothingCameBefore() {
		Task task = newTask();
		RobotOrder order = task.start(T0);

		task.finishOrder(order.orderId(), completed(), T1);

		assertThat(task.getOrders().getFirst().getStatus()).isEqualTo(OrderStatus.COMPLETED);
		assertThat(task.getOrders().getFirst().getAcceptedAt()).as("끝난 보고를 수락으로도 본다 (API 4.2)").isEqualTo(T1);
	}

	@Test
	void orderFinishedAfterNoResponseFillsAcceptedAtButKeepsEarlierAcceptance() {
		Task late = newTask();
		RobotOrder lateOrder = late.start(T0);
		late.markNoResponse(lateOrder.orderId(), T1);

		late.finishOrder(lateOrder.orderId(), completed(), T2);

		assertThat(late.getOrders().getFirst().getAcceptedAt()).isEqualTo(T2);

		Task accepted = newTask();
		RobotOrder acceptedOrder = accepted.start(T0);
		accepted.acceptOrder(acceptedOrder.orderId(), T0);

		accepted.finishOrder(acceptedOrder.orderId(), completed(), T2);

		assertThat(accepted.getOrders().getFirst().getAcceptedAt()).as("먼저 받은 수락 시각을 덮지 않는다").isEqualTo(T0);
	}

	@Test
	void boltIdsFromRobotAreNormalized() {
		Task task = newTask();

		RobotOrder maintenance = afterInspection(task, Map.of(" B01 ", RobotVerdict.LOOSE_SUSPECTED,
				"b02", RobotVerdict.OK, "B03", RobotVerdict.OK));

		assertThat(task.getBolts()).as("등록부의 볼트로 맞춘다").hasSize(3).allMatch(TaskBolt::isRegistered);
		assertThat(maintenance.orderType()).isEqualTo(OrderType.MAINTENANCE);
		assertThatThrownBy(() -> inspected("b".repeat(51), RobotVerdict.OK))
				.isInstanceOf(IllegalArgumentException.class);
	}

	@Test
	void lateInspectionResultAfterVerdictIsIgnored() {
		Task task = newTask();
		afterInspection(task, verdicts(RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK, RobotVerdict.OK));
		String inspectionId = task.getOrders().getFirst().getOrderId();

		assertThat(task.recordInspection(inspectionId, inspected("b01", RobotVerdict.OK), T2).kind())
				.isEqualTo(EventHandling.Kind.IGNORED);
		assertThat(task.recordInspection(inspectionId, inspected("b99", RobotVerdict.OK), T2).kind())
				.isEqualTo(EventHandling.Kind.IGNORED);
		assertThat(bolt(task, "b01").getRobotVerdict()).as("판정 근거가 바뀌지 않는다")
				.isEqualTo(RobotVerdict.LOOSE_SUSPECTED);
		assertThat(task.getBolts()).hasSize(3);
	}

	@Test
	void boltResultsOutsideTheMaintenanceOrderAreIgnored() {
		Task task = newTask();
		RobotOrder maintenance = afterInspection(task, verdicts(RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK,
				RobotVerdict.OK));

		assertThat(task.recordFasten(maintenance.orderId(), new FastenReport("b02", "SKT7", 1f, null,
				FastenResult.OK), T1).kind()).isEqualTo(EventHandling.Kind.IGNORED);
		assertThat(task.recordInspection(maintenance.orderId(), inspected("b02", RobotVerdict.OK), T1).kind())
				.isEqualTo(EventHandling.Kind.IGNORED);
		assertThat(bolt(task, "b02").getFastenResult()).isNull();
		assertThat(bolt(task, "b02").getRecheckVerdict()).isNull();
	}

	@Test
	void longBitIdIsTruncatedInsteadOfFailingTheReport() {
		Task task = newTask();
		RobotOrder order = task.start(T0);

		task.recordStepFinished(order.orderId(), new StepReport(1, StepType.NAVIGATE, StepOutcome.SUCCEEDED, 0, null,
				null, T0, T1, "X".repeat(40)), T1);

		assertThat(step(task, 1).getAttempts().getFirst().getBitId()).hasSize(TaskStepAttempt.BIT_ID_MAX_LENGTH);
	}

	@Test
	void emptyResumeIsToldApartByStatus() {
		Task task = newTask();
		RobotOrder maintenance = afterInspection(task, verdicts(RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK,
				RobotVerdict.OK));
		task.acceptOrder(maintenance.orderId(), T1);
		task.halt(FailureCode.STOP_REQUESTED, T1);
		// 멈춘 동안 로봇이 지시를 끝냈지만 정비 뒤 확인 결과는 오지 않았다
		succeedSteps(task, maintenance);
		task.finishOrder(maintenance.orderId(), completed(), T1);

		assertThat(task.resume(T2)).isEmpty();
		assertThat(task.getStatus()).as("빈 값이지만 살아 있는 지시가 아니라 다시 멈춘 것이다").isEqualTo(TaskStatus.HALTED);
		assertThat(task.getHaltReason()).isEqualTo(FailureCode.BOLT_CHECK_FAILED);
	}

	@Test
	void reviewIsRecordedOnceOnCompletedTaskWithoutChangingStatus() {
		Task task = completedTask();
		int changes = task.getStatusChanges().size();

		task.review(false, "  마킹 어긋남  ", null, T2);

		assertThat(task.getStatus()).isEqualTo(TaskStatus.COMPLETED);
		assertThat(task.getStatusChanges()).as("상태 전이가 아니다").hasSize(changes);
		assertThat(task.getReview().isPassed()).isFalse();
		assertThat(task.getReview().getNote()).isEqualTo("마킹 어긋남");
		assertThat(task.getReview().getReviewedAt()).isEqualTo(T2);
		assertThatThrownBy(() -> task.review(true, null, null, T2)).isInstanceOfSatisfying(
				TaskAlreadyRecordedException.class,
				e -> assertThat(e.reason()).isEqualTo(TaskAlreadyRecordedException.Reason.ALREADY_REVIEWED));
		assertThat(task.getReview().isPassed()).as("처음 기록을 지킨다").isFalse();
		assertThatThrownBy(() -> task.resolveInspection("점검", null, T2)).isInstanceOf(InvalidTaskTransitionException.class);
	}

	@Test
	void reviewNeedsCompletedTask() {
		Task task = newTask();

		assertThatThrownBy(() -> task.review(true, null, null, T1)).isInstanceOf(InvalidTaskTransitionException.class);
		task.start(T0);
		assertThatThrownBy(() -> task.review(true, null, null, T1)).isInstanceOf(InvalidTaskTransitionException.class);
		assertThat(task.getReview()).isNull();
	}

	@Test
	void inspectionResolutionIsRecordedOnceOnEscalatedTask() {
		Task task = newTask();
		assertEscalated(task, verdicts(RobotVerdict.UNKNOWN, RobotVerdict.OK, RobotVerdict.OK));
		int changes = task.getStatusChanges().size();

		task.resolveInspection("   ", null, T2);

		assertThat(task.getStatus()).isEqualTo(TaskStatus.ESCALATED);
		assertThat(task.getStatusChanges()).hasSize(changes);
		assertThat(task.getInspectionResolution().getNote()).as("빈 메모는 남기지 않는다").isNull();
		assertThat(task.getInspectionResolution().getResolvedAt()).isEqualTo(T2);
		assertThatThrownBy(() -> task.resolveInspection("다시", null, T2)).isInstanceOfSatisfying(
				TaskAlreadyRecordedException.class,
				e -> assertThat(e.reason()).isEqualTo(TaskAlreadyRecordedException.Reason.ALREADY_RESOLVED));
		assertThatThrownBy(() -> task.review(true, null, null, T2)).isInstanceOf(InvalidTaskTransitionException.class);
	}

	// --- 준비 ---

	private static Task newTask() {
		return Task.create("mm-01", "eq-lin-01", 7L, BOLTS, T0);
	}

	/** b01 만 풀림 의심 → 정비 지시 1건 → 복귀까지 끝나 COMPLETED 인 작업 */
	private static Task completedTask() {
		Task task = newTask();
		RobotOrder maintenance = afterInspection(task,
				verdicts(RobotVerdict.LOOSE_SUSPECTED, RobotVerdict.OK, RobotVerdict.OK));
		recheck(task, maintenance, "b01", RobotVerdict.OK);
		complete(task, next(task.finishOrder(maintenance.orderId(), completed(), T1)));
		assertThat(task.getStatus()).isEqualTo(TaskStatus.COMPLETED);
		return task;
	}

	/** b01, b02, b03 순서의 점검 결과 */
	private static Map<String, RobotVerdict> verdicts(RobotVerdict b01, RobotVerdict b02, RobotVerdict b03) {
		Map<String, RobotVerdict> verdicts = new LinkedHashMap<>();
		verdicts.put("b01", b01);
		verdicts.put("b02", b02);
		verdicts.put("b03", b03);
		return verdicts;
	}

	/** 작업을 시작하고 점검 지시를 결과와 함께 끝낸 뒤, 이어서 보낼 지시를 돌려준다 */
	private static RobotOrder afterInspection(Task task, Map<String, RobotVerdict> results) {
		RobotOrder inspection = task.start(T0);
		task.acceptOrder(inspection.orderId(), T0);
		succeedSteps(task, inspection);
		inspectAll(task, inspection, results);
		return next(task.finishOrder(inspection.orderId(), completed(), T1));
	}

	private static void assertEscalated(Task task, Map<String, RobotVerdict> results) {
		RobotOrder ret = afterInspection(task, results);

		assertThat(task.getInspectionVerdict()).isEqualTo(InspectionVerdict.UNDETERMINED);
		assertThat(ret.orderType()).isEqualTo(OrderType.RETURN);
		complete(task, ret);
		assertThat(task.getStatus()).isEqualTo(TaskStatus.ESCALATED);
	}

	/** 복귀 지시가 첫 단계에서 실패해 멈춘 작업으로 만든다 */
	private static void haltDuringReturn(Task task, RobotOrder ret) {
		assertThat(ret.orderType()).isEqualTo(OrderType.RETURN);
		task.acceptOrder(ret.orderId(), T1);
		task.finishOrder(ret.orderId(),
				new OrderReport(OrderResult.FAILED, ret.steps().getFirst().seq(), FailureCode.NAV_FAILED), T1);
		assertThat(task.getStatus()).isEqualTo(TaskStatus.HALTED);
	}

	private static void inspectAll(Task task, RobotOrder order, Map<String, RobotVerdict> results) {
		results.forEach((boltId, verdict) -> task.recordInspection(order.orderId(), inspected(boltId, verdict), T1));
	}

	/** 정비 지시의 단계를 모두 성공시키고 정비 뒤 확인 결과를 남긴다 (지시는 끝내지 않는다) */
	private static void recheck(Task task, RobotOrder maintenance, String boltId, RobotVerdict verdict) {
		task.acceptOrder(maintenance.orderId(), T1);
		succeedSteps(task, maintenance);
		task.recordInspection(maintenance.orderId(), inspected(boltId, verdict), T1);
	}

	/** 지시를 수락하고 모든 단계를 성공시킨 뒤 지시를 끝낸다 */
	private static EventHandling complete(Task task, RobotOrder order) {
		task.acceptOrder(order.orderId(), T1);
		succeedSteps(task, order);
		return task.finishOrder(order.orderId(), completed(), T1);
	}

	private static void succeedSteps(Task task, RobotOrder order) {
		order.steps().forEach(step -> succeed(task, order, step.seq()));
	}

	private static void succeed(Task task, RobotOrder order, int seq) {
		task.recordStepStarted(order.orderId(), seq, order.steps().get(seq - 1).action(), T0, T0);
		task.recordStepFinished(order.orderId(), succeeded(seq, order.steps().get(seq - 1).action()), T1);
	}

	private static TaskStep step(Task task, int seq) {
		return task.getSteps().get(seq - 1);
	}

	private static TaskBolt bolt(Task task, String boltId) {
		return task.getBolts().stream().filter(bolt -> bolt.getBoltId().equals(boltId)).findFirst().orElseThrow();
	}

	private static RobotOrder next(EventHandling handling) {
		assertThat(handling.kind()).isEqualTo(EventHandling.Kind.APPLIED);
		return handling.nextOrder().orElseThrow();
	}

	static OrderReport completed() {
		return new OrderReport(OrderResult.COMPLETED, null, null);
	}

	static StepReport succeeded(int stepSeq, StepType action) {
		return new StepReport(stepSeq, action, StepOutcome.SUCCEEDED, 0, null, null, T0, T1, null);
	}

	static StepReport failed(int stepSeq, StepType action, FailureCode code) {
		return new StepReport(stepSeq, action, StepOutcome.FAILED, 3, code, "재시도 3번 뒤 실패", T0, T1, null);
	}

	static InspectionReport inspected(String boltId, RobotVerdict verdict) {
		TorqueMark mark = switch (verdict) {
			case OK -> TorqueMark.ALIGNED;
			case LOOSE_SUSPECTED -> TorqueMark.MISALIGNED;
			case UNKNOWN -> TorqueMark.NOT_VISIBLE;
		};
		return new InspectionReport(boltId, mark, verdict, "/evidence/" + boltId + ".jpg");
	}

}
