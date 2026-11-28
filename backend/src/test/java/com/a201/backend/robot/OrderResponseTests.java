package com.a201.backend.robot;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;

import java.time.Duration;
import java.util.List;

import org.junit.jupiter.api.Test;

import com.a201.backend.task.FailureCode;
import com.a201.backend.task.OrderStatus;
import com.a201.backend.task.Task;
import com.a201.backend.task.TaskOrder;
import com.a201.backend.task.TaskStatus;

/**
 * 지시의 수락·거절·응답 없음 (통신 규격 6.1, 6.4). 테스트 케이스 11~16.
 * 응답 없음은 작업을 멈추므로 사람 리뷰 2인 대상이다 ({@link OrderResponseCheck}).
 */
class OrderResponseTests extends RobotMqttTestBase {

	@Test
	void stateShowingOrderAcceptsIt() {
		Task task = startTask(EQUIPMENT);

		sendState("AUTO", orderOf(task), "ACCEPTED");

		await().atMost(WAIT).until(() -> latestOrder(task).getStatus() == OrderStatus.ACCEPTED);
		assertThat(task(task.getId()).getStatus()).isEqualTo(TaskStatus.RUNNING);
	}

	@Test
	void rejectedOrderHaltsTask() {
		Task task = startTask(EQUIPMENT);

		robot.state("AUTO", null, null, orderOf(task), "BUSY");

		await().atMost(WAIT).until(() -> task(task.getId()).getStatus() == TaskStatus.HALTED);
		assertThat(task(task.getId()).getHaltReason()).isEqualTo(FailureCode.ORDER_REJECTED);
		TaskOrder order = latestOrder(task);
		assertThat(order.getStatus()).isEqualTo(OrderStatus.REJECTED);
		assertThat(order.getRejectReason()).isEqualTo("BUSY");
	}

	@Test
	void noResponseWithinFiveSecondsHaltsTask() {
		Task task = startTask(EQUIPMENT);

		clock.advance(Duration.ofMillis(4900));
		ticker.tick();

		assertThat(latestOrder(task).getStatus()).isEqualTo(OrderStatus.SENT);
		assertThat(task(task.getId()).getStatus()).isEqualTo(TaskStatus.RUNNING);

		clock.advance(Duration.ofMillis(100));
		ticker.tick();

		assertThat(latestOrder(task).getStatus()).isEqualTo(OrderStatus.NO_RESPONSE);
		assertThat(task(task.getId()).getStatus()).isEqualTo(TaskStatus.HALTED);
		assertThat(task(task.getId()).getHaltReason()).isEqualTo(FailureCode.NO_RESPONSE);
	}

	@Test
	void overdueOrderAlreadyShownInStateIsAccepted() {
		Task task = startTask(EQUIPMENT);
		// 메모리의 state 에 그 지시가 있지만 수락을 알리지 못한 경우 (state 를 받을 때 수락 처리가 실패했거나, 지시를 기록하기 전에 받음)
		store.updateState(ROBOT, new RobotState(ROBOT, 1L, "AUTO", orderOf(task), "RUNNING", null, null, null, null,
				null, List.of(), List.of(), List.of(), null), clock.instant());

		clock.advance(Duration.ofSeconds(5));
		ticker.tick();

		assertThat(latestOrder(task).getStatus()).isEqualTo(OrderStatus.ACCEPTED);
		assertThat(task(task.getId()).getStatus()).isEqualTo(TaskStatus.RUNNING);
	}

	@Test
	void waitsFiveSecondsAfterReconnectBeforeJudging() {
		Task task = startTask(EQUIPMENT);
		clock.advance(Duration.ofSeconds(1));
		broker.connected(clock.instant());

		clock.advance(Duration.ofSeconds(4));
		ticker.tick();

		assertThat(latestOrder(task).getStatus()).as("보낸 지 5초지만 다시 붙은 지 4초").isEqualTo(OrderStatus.SENT);

		clock.advance(Duration.ofSeconds(1));
		ticker.tick();

		assertThat(latestOrder(task).getStatus()).isEqualTo(OrderStatus.NO_RESPONSE);
	}

	@Test
	void lateAcceptanceAfterNoResponseOnlyFixesOrderRecord() {
		Task task = startTask(EQUIPMENT);
		clock.advance(Duration.ofSeconds(5));
		ticker.tick();
		assertThat(task(task.getId()).getStatus()).isEqualTo(TaskStatus.HALTED);

		sendState("AUTO", orderOf(task), "RUNNING");

		await().atMost(WAIT).until(() -> latestOrder(task).getStatus() == OrderStatus.ACCEPTED);
		Task halted = task(task.getId());
		assertThat(halted.getStatus()).as("로봇과 맞추는 것(pause)은 #98").isEqualTo(TaskStatus.HALTED);
		assertThat(halted.getHaltReason()).isEqualTo(FailureCode.NO_RESPONSE);
	}

	private TaskOrder latestOrder(Task task) {
		return task(task.getId()).getLatestOrder().orElseThrow();
	}

	private static String orderOf(Task task) {
		return "ord-" + task.getId() + "-1";
	}

}
