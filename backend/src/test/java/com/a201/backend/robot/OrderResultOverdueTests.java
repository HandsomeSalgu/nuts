package com.a201.backend.robot;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;

import java.time.Duration;

import org.junit.jupiter.api.Test;

import com.a201.backend.task.OrderStatus;
import com.a201.backend.task.OrderType;
import com.a201.backend.task.RobotView;
import com.a201.backend.task.Task;
import com.a201.backend.task.TaskStatus;
import com.a201.backend.task.api.TaskSummaryResponse;

/**
 * 로봇은 지시를 끝냈다고 알리는데 끝 보고(ORDER_FINISHED)가 오지 않을 때 작업에 켜는 표시
 * (통신 규격 6.4, API 4.2 order_result_overdue). 작업 상태와 지시 상태는 바꾸지 않는다.
 */
class OrderResultOverdueTests extends RobotMqttTestBase {

	@Test
	void finishedInStateWithoutReportIsFlaggedAfterTenSeconds() {
		Task task = startTask(EQUIPMENT);
		robotFinished(task);

		clock.advance(Duration.ofMillis(9900));
		ticker.tick();

		assertThat(task(task.getId()).isOrderResultOverdue()).isFalse();

		clock.advance(Duration.ofMillis(100));
		ticker.tick();

		Task flagged = task(task.getId());
		assertThat(flagged.isOrderResultOverdue()).isTrue();
		assertThat(flagged.getStatus()).as("작업 상태는 그대로").isEqualTo(TaskStatus.RUNNING);
		assertThat(flagged.getLatestOrder().orElseThrow().getStatus()).as("지시 상태도 그대로")
			.isEqualTo(OrderStatus.ACCEPTED);
		assertThat(TaskSummaryResponse.from(taskService.getSummary(task.getId())).orderResultOverdue())
			.as("작업 목록 항목과 task.updated")
			.isTrue();
	}

	@Test
	void lateReportClearsFlagAndTaskGoesOn() {
		Task task = startTask(EQUIPMENT);
		robotFinished(task);
		clock.advance(OrderResultCheck.RESULT_WAIT);
		ticker.tick();
		assertThat(task(task.getId()).isOrderResultOverdue()).isTrue();

		sendEvent("ORDER_FINISHED", orderOf(task), "result", "COMPLETED", "eventCount", 0);

		Task after = task(task.getId());
		assertThat(after.isOrderResultOverdue()).isFalse();
		assertThat(after.getStatus()).isEqualTo(TaskStatus.RUNNING);
		assertThat(after.getLatestOrder().orElseThrow().getOrderType()).as("확인 결과가 없어 판정 불가 → 복귀 지시")
			.isEqualTo(OrderType.RETURN);
	}

	@Test
	void reportArrivingInTimeIsNeverFlagged() {
		Task task = startTask(EQUIPMENT);
		robotFinished(task);
		clock.advance(Duration.ofSeconds(5));
		sendEvent("ORDER_FINISHED", orderOf(task), "result", "COMPLETED", "eventCount", 0);

		clock.advance(OrderResultCheck.RESULT_WAIT);
		ticker.tick();

		assertThat(task(task.getId()).isOrderResultOverdue()).isFalse();
		assertThat(flaggedOrders()).isZero();
	}

	@Test
	void finishSeenIsNotRecordedWhenReportCameFirst() {
		Task task = startTask(EQUIPMENT);
		String order = orderOf(task);
		sendState("AUTO", order, "RUNNING");
		sendEvent("ORDER_FINISHED", order, "result", "COMPLETED", "eventCount", 0);

		sendState("IDLE", order, "COMPLETED");
		// 콜백 스레드는 하나다. 다음 state 를 받았으면 앞 state 의 처리는 끝났다
		sendState("IDLE", order, "COMPLETED");

		assertThat(jdbc.queryForObject("SELECT count(*) FROM task_order WHERE finish_seen_at IS NOT NULL", Integer.class))
			.isZero();
	}

	@Test
	void heldReportIsNotOverdue() {
		Task task = startTask(EQUIPMENT);
		robotFinished(task);
		clock.advance(Duration.ofSeconds(5));
		// 이벤트 3건 중 0건을 받아, 남은 이벤트를 기다리며 둔다 (통신 규격 4.3)
		sendEvent("ORDER_FINISHED", orderOf(task), "result", "COMPLETED", "eventCount", 3);
		assertThat(heldFinishes()).isEqualTo(1);

		clock.advance(Duration.ofSeconds(5));
		ticker.tick();

		assertThat(heldFinishes()).as("끝남을 본 지 10초, 끝 보고를 받은 지 5초").isEqualTo(1);
		assertThat(task(task.getId()).isOrderResultOverdue()).as("끝 보고는 왔다").isFalse();
		assertThat(flaggedOrders()).isZero();
	}

	@Test
	void waitsTenSecondsAfterReconnectBeforeFlagging() {
		Task task = startTask(EQUIPMENT);
		robotFinished(task);
		clock.advance(Duration.ofSeconds(5));
		broker.connected(clock.instant());

		clock.advance(Duration.ofSeconds(5));
		ticker.tick();

		assertThat(task(task.getId()).isOrderResultOverdue()).as("끝남을 본 지 10초지만 다시 붙은 지 5초. 끝 보고가 세션에서 올 수 있다")
			.isFalse();

		clock.advance(Duration.ofSeconds(5));
		ticker.tick();

		assertThat(task(task.getId()).isOrderResultOverdue()).isTrue();
	}

	@Test
	void haltedTaskIsFlaggedAndAbortedTaskIsNotCheckedAgain() {
		Task task = startTask(EQUIPMENT);
		String order = orderOf(task);
		robotFinished(task);
		taskService.stop(task.getId(), operator());
		clock.advance(OrderResultCheck.RESULT_WAIT);
		ticker.tick();

		Task halted = task(task.getId());
		assertThat(halted.getStatus()).isEqualTo(TaskStatus.HALTED);
		assertThat(halted.isOrderResultOverdue()).as("재개가 ORDER_RESULT_PENDING 으로 거절되는 이유를 보여 준다").isTrue();

		// 로봇이 끝낸 지시에는 cancel 을 보내지 않아, 종료한 작업에 지시가 살아 있는 채로 남는다
		taskService.abort(task.getId(), operator(), id -> new RobotView(true, true, order, "COMPLETED"));

		Task aborted = task(task.getId());
		assertThat(aborted.getStatus()).isEqualTo(TaskStatus.ABORTED);
		assertThat(aborted.getLatestOrder().orElseThrow().getStatus()).isEqualTo(OrderStatus.ACCEPTED);
		assertThat(aborted.isOrderResultOverdue()).isFalse();
	}

	@Test
	void abortedBeforeFlaggingIsNotCheckedAgain() {
		Task task = startTask(EQUIPMENT);
		String order = orderOf(task);
		robotFinished(task);
		taskService.stop(task.getId(), operator());
		taskService.abort(task.getId(), operator(), id -> new RobotView(true, true, order, "COMPLETED"));

		clock.advance(OrderResultCheck.RESULT_WAIT);

		assertThat(taskService.ordersAwaitingResultSince(clock.instant().minus(OrderResultCheck.RESULT_WAIT)))
			.as("끝난 작업의 지시는 1초 확인이 다시 보지 않는다")
			.isEmpty();
		ticker.tick();
		assertThat(flaggedOrders()).isZero();
	}

	/** 지시를 수락한 로봇이 state 로 지시가 끝났다고 알리고, 서버가 그때를 남길 때까지 기다린다. 끝 보고는 보내지 않는다 */
	private void robotFinished(Task task) {
		String order = orderOf(task);
		sendState("AUTO", order, "RUNNING");
		sendState("IDLE", order, "COMPLETED");
		await().atMost(WAIT)
			.until(() -> jdbc.queryForObject("SELECT finish_seen_at IS NOT NULL FROM task_order WHERE order_id = ?",
					Boolean.class, order));
	}

	private int flaggedOrders() {
		return jdbc.queryForObject("SELECT count(*) FROM task_order WHERE result_overdue_at IS NOT NULL", Integer.class);
	}

	private static String orderOf(Task task) {
		return "ord-" + task.getId() + "-1";
	}

}
