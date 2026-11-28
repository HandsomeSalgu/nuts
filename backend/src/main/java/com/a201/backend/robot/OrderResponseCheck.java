package com.a201.backend.robot;

import java.time.Duration;
import java.time.Instant;
import java.util.Optional;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

import com.a201.backend.robot.RobotState.RejectedOrder;
import com.a201.backend.robot.RobotStateStore.RobotSnapshot;
import com.a201.backend.task.SentOrder;
import com.a201.backend.task.TaskService;

/**
 * 보낸 지시를 로봇이 수락·거절했는지 로봇 state 로 확인하고, 정한 시간 안에 없으면 응답 없음으로 둔다 (통신 규격 6.1).
 * 앱 수준 ack 는 없다 (2026-10-29 BE 결정).
 *
 * <p>응답 없음은 작업을 HALTED(NO_RESPONSE)로 바꾸므로 사람 리뷰 2인 대상이다 (2026-10-30 사용자 결정, Docs/AI_GUIDE.md 5장).
 * 로봇에 명령은 보내지 않는다. 응답 없음으로 정리한 지시가 늦게 수락되면 기록만 고치고, 작업과 로봇을 맞추는 것(pause)은
 * #98 에서 사람이 정한다 (통신 규격 6.4).
 */
@Component
class OrderResponseCheck {

	/** 메시지 만료 3초에 state 발행 지연을 더한 값 (통신 규격 6.1) */
	static final Duration RESPONSE_TIMEOUT = Duration.ofSeconds(5);

	private static final Logger log = LoggerFactory.getLogger(OrderResponseCheck.class);

	private final TaskService taskService;

	private final RobotStateStore store;

	private final BrokerConnection broker;

	OrderResponseCheck(TaskService taskService, RobotStateStore store, BrokerConnection broker) {
		this.taskService = taskService;
		this.store = store;
		this.broker = broker;
	}

	/**
	 * state 를 받았을 때. 수락하거나 거절한 지시가 바로 전 state 와 달라졌을 때만 작업에 알린다.
	 * state 는 1Hz 로 같은 값이 계속 오기 때문이다. 서버가 다시 시작하면 처음 받은 state 로 한 번 알린다.
	 *
	 * @param previous 바로 전에 받은 state. 처음이면 null
	 */
	void onState(RobotState previous, RobotState current) {
		String accepted = current.orderId();
		if (accepted != null && (previous == null || !accepted.equals(previous.orderId()))) {
			taskService.acceptOrder(accepted);
		}
		String rejected = rejectedOrderId(current);
		if (rejected != null && !rejected.equals(previous == null ? null : rejectedOrderId(previous))) {
			taskService.rejectOrder(rejected, current.rejectedOrder().reason());
		}
	}

	/**
	 * 보낸 지 {@link #RESPONSE_TIMEOUT} 이 지나도록 SENT 인 지시를 정리한다. 마지막 state 에 그 지시가 보이면 수락·거절로,
	 * 아니면 응답 없음으로 둔다. 다시 보내지 않는다.
	 * 서버가 브로커에 붙어 있지 않거나 붙은 지 {@link #RESPONSE_TIMEOUT} 이 안 됐으면 판단하지 않는다.
	 * 재시작·재접속 직후에는 retain 된 state 를 아직 받지 못했을 수 있다 (통신 규격 6.4).
	 */
	void checkOverdue(Instant now) {
		Optional<Instant> connectedAt = broker.connectedSince();
		if (connectedAt.isEmpty() || connectedAt.get().plus(RESPONSE_TIMEOUT).isAfter(now)) {
			return;
		}
		for (SentOrder order : taskService.ordersSentBefore(now.minus(RESPONSE_TIMEOUT))) {
			RobotState state = store.get(order.robotId()).map(RobotSnapshot::state).orElse(null);
			if (state != null && order.orderId().equals(state.orderId())) {
				taskService.acceptOrder(order.orderId());
			}
			else if (state != null && order.orderId().equals(rejectedOrderId(state))) {
				taskService.rejectOrder(order.orderId(), state.rejectedOrder().reason());
			}
			else {
				log.warn("로봇 {} 에 보낸 지시 {} 가 {}초 동안 수락·거절되지 않아 응답 없음으로 둔다", order.robotId(),
						order.orderId(), RESPONSE_TIMEOUT.toSeconds());
				taskService.markNoResponse(order.orderId());
			}
		}
	}

	private static String rejectedOrderId(RobotState state) {
		RejectedOrder rejected = state.rejectedOrder();
		return rejected == null ? null : rejected.orderId();
	}

}
