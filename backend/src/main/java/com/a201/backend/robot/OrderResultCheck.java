package com.a201.backend.robot;

import java.time.Duration;
import java.time.Instant;
import java.util.Objects;
import java.util.Optional;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

import com.a201.backend.task.RobotView;
import com.a201.backend.task.TaskService;

/**
 * 로봇은 지시를 끝냈다고 알리는데(state 의 orderState) 끝 보고(ORDER_FINISHED)가 오지 않는 것을 찾아 작업에 표시한다
 * (통신 규격 6.4, API 4.2 order_result_overdue). 2026-11-13 PM·FE: 새 관제 메시지 대신 작업 필드로 알린다.
 * 작업 상태는 바꾸지 않고 로봇에 명령도 보내지 않는다. 끝 보고가 뒤에 오면 평소대로 처리하고 표시는 꺼진다.
 *
 * <p>기다리는 시간은 서버가 state 에서 끝남을 처음 본 때부터 센다. 그 시각을 지시에 남겨 두므로 서버가 재시작해도 이어진다.
 */
@Component
class OrderResultCheck {

	/**
	 * 로봇이 지시를 끝냈다고 알린 뒤 끝 보고를 기다리는 시간. PM·FE 가 정한 5~10초 안에서 남은 이벤트를 기다리는 시간
	 * ({@link RobotInbox#FINISH_WAIT})과 같게 두었다. 1초마다 확인하므로 표시는 10초에서 11초 사이에 켜진다
	 */
	static final Duration RESULT_WAIT = Duration.ofSeconds(10);

	private static final Logger log = LoggerFactory.getLogger(OrderResultCheck.class);

	private final TaskService taskService;

	private final ReceivedRobotEventRepository events;

	private final BrokerConnection broker;

	OrderResultCheck(TaskService taskService, ReceivedRobotEventRepository events, BrokerConnection broker) {
		this.taskService = taskService;
		this.events = events;
		this.broker = broker;
	}

	/**
	 * state 를 받았을 때. 지시가 끝났다고 보이면 처음 본 때를 지시에 남긴다. state 는 1Hz 로 같은 값이 계속 오므로
	 * 지시나 지시 상태가 바뀌었을 때만 본다. 지시 수락을 반영한 뒤에 부른다.
	 *
	 * @param previous 바로 전에 받은 state. 처음이면 null
	 * @param fresh    바뀌지 않았어도 볼 state 인지: ONLINE 이 된 뒤 첫 state 이거나 retain state
	 */
	void onState(RobotState previous, RobotState current, boolean fresh) {
		if (current.orderId() == null || !RobotView.isFinished(current.orderState())) {
			return;
		}
		if (!fresh && previous != null && current.orderId().equals(previous.orderId())
				&& Objects.equals(current.orderState(), previous.orderState())) {
			return;
		}
		taskService.noteOrderFinishSeen(current.orderId());
	}

	/**
	 * 로봇이 끝냈다고 알린 지 {@link #RESULT_WAIT} 가 지나도록 끝 보고가 없는 지시를 작업에 표시한다 (1초마다 {@link RobotTicker}).
	 * 끝 보고는 받았고 남은 이벤트를 기다리는 지시({@link RobotInbox} 가 남겨 둔 ORDER_FINISHED)는 표시하지 않는다.
	 * 서버가 브로커에 붙어 있지 않거나 붙은 지 {@link #RESULT_WAIT} 가 안 됐으면 판단하지 않는다. 끊긴 동안의 끝 보고가
	 * 세션에 쌓여 있다가 곧 올 수 있다 (통신 규격 7장 세션 유지).
	 */
	void checkOverdue(Instant now) {
		Optional<Instant> connectedAt = broker.connectedSince();
		if (connectedAt.isEmpty() || connectedAt.get().plus(RESULT_WAIT).isAfter(now)) {
			return;
		}
		for (String orderId : taskService.ordersAwaitingResultSince(now.minus(RESULT_WAIT))) {
			if (events.findFirstByOrderIdAndHeldPayloadIsNotNull(orderId).isPresent()) {
				continue;
			}
			if (taskService.markOrderResultOverdue(orderId)) {
				log.warn("로봇이 지시 {} 를 끝냈다고 알린 지 {}초가 지나도록 끝 보고(ORDER_FINISHED)가 오지 않아 작업에 표시한다", orderId,
						RESULT_WAIT.toSeconds());
			}
		}
	}

}
