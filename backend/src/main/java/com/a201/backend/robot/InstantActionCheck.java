package com.a201.backend.robot;

import java.time.Instant;
import java.util.List;
import java.util.Optional;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

import com.a201.backend.robot.RobotState.ActionState;
import com.a201.backend.robot.RobotStateStore.RobotSnapshot;
import com.a201.backend.task.EventHandling;
import com.a201.backend.task.SentInstantAction;
import com.a201.backend.task.TaskService;

/**
 * 운영자 조작과 서버가 보낸 즉시 명령(pause, resume, cancel)의 결과를 로봇 state 의 actionStates 로 확인하고,
 * 정한 시간 안에 없으면 응답 없음(NO_ACK)으로 둔다 (통신 규격 4.5, 6.1).
 *
 * <p>로봇이 재개를 받아들이면 작업이 RUNNING 이 되므로 사람 리뷰 2인 대상이다.
 * 응답 없음으로 정리한 즉시 명령이 늦게 처리되면 기록만 고친다. 그 때문에 멈춘 작업인데 로봇이 움직이면
 * {@link HaltedOrderCheck} 가 pause 를 보낸다 (통신 규격 6.4). 운영자 pause 가 응답 없음이면 거기에 알려 한 번 더 보게 한다.
 */
@Component
class InstantActionCheck {

	static final String FINISHED = "FINISHED";

	static final String FAILED = "FAILED";

	private static final Logger log = LoggerFactory.getLogger(InstantActionCheck.class);

	private final TaskService taskService;

	private final RobotStateStore store;

	private final RobotPublisher publisher;

	private final BrokerConnection broker;

	private final HaltedOrderCheck haltedCheck;

	InstantActionCheck(TaskService taskService, RobotStateStore store, RobotPublisher publisher,
			BrokerConnection broker, HaltedOrderCheck haltedCheck) {
		this.taskService = taskService;
		this.store = store;
		this.publisher = publisher;
		this.broker = broker;
		this.haltedCheck = haltedCheck;
	}

	/**
	 * state 를 받았을 때. 끝난(FINISHED, FAILED) 즉시 명령이 바로 전 state 와 달라졌을 때만 작업에 알린다.
	 * state 는 1Hz 로 같은 값이 계속 오기 때문이다. 서버가 다시 시작하면 처음 받은 state 로 한 번 알린다.
	 *
	 * @param previous 바로 전에 받은 state. 처음이면 null
	 */
	void onState(String robotId, RobotState previous, RobotState current) {
		List<ActionState> before = previous == null ? List.of() : finishedActions(previous);
		for (ActionState action : finishedActions(current)) {
			if (!before.contains(action)) {
				recordSafely(robotId, action);
			}
		}
	}

	/**
	 * 보낸 지 {@link OrderResponseCheck#RESPONSE_TIMEOUT} 이 지나도록 결과가 없는 즉시 명령을 정리한다.
	 * 마지막 state 에 결과가 보이면 그 결과로, 아니면 응답 없음으로 둔다. 다시 보내지 않는다.
	 * 서버가 브로커에 붙어 있지 않거나 붙은 지 그 시간이 안 됐으면 판단하지 않는다 (retain 된 state 를 아직 못 받았을 수 있다).
	 */
	void checkOverdue(Instant now) {
		Optional<Instant> connectedAt = broker.connectedSince();
		if (connectedAt.isEmpty() || connectedAt.get().plus(OrderResponseCheck.RESPONSE_TIMEOUT).isAfter(now)) {
			return;
		}
		Instant cutoff = now.minus(OrderResponseCheck.RESPONSE_TIMEOUT);
		for (SentInstantAction sent : taskService.instantActionsSentBefore(cutoff)) {
			Optional<ActionState> shown = store.get(sent.robotId())
				.map(RobotSnapshot::state)
				.flatMap(state -> finishedActions(state).stream()
					.filter(action -> sent.actionId().equals(action.actionId()))
					.findFirst());
			if (shown.isPresent()) {
				recordSafely(sent.robotId(), shown.get());
			}
			else {
				log.warn("로봇 {} 에 보낸 즉시 명령 {} 가 {}초 동안 처리되지 않아 응답 없음으로 둔다", sent.robotId(),
						sent.actionId(), OrderResponseCheck.RESPONSE_TIMEOUT.toSeconds());
				EventHandling noAck = taskService.markActionNoAck(sent.actionId());
				if (noAck.kind() != EventHandling.Kind.IGNORED && sent.operatorPause()) {
					haltedCheck.onOperatorPauseUnanswered(sent.robotId());
				}
			}
		}
	}

	/**
	 * 결과를 작업에 알리고, 재개가 받아들여져 보낼 지시가 생기면 커밋된 뒤에 보낸다.
	 * 하나가 실패해도 같은 state 의 다른 결과는 반영한다. 실패한 것은 기다리는 중이면 {@link #checkOverdue} 가 state 를 다시 본다.
	 */
	private void recordSafely(String robotId, ActionState action) {
		try {
			taskService.recordActionResult(action.actionId(), FINISHED.equals(action.status()), action.reason())
				.nextOrder()
				.ifPresent(order -> publisher.publishOrder(robotId, order));
		}
		catch (RuntimeException e) {
			log.error("로봇 {} 의 즉시 명령 {} 결과를 반영하지 못했다", robotId, action.actionId(), e);
		}
	}

	/** 원격 조작 시작·끝(teleopStart, teleopEnd)은 작업 조작이 아니라 {@link TeleopSessions} 가 확인한다 */
	private static List<ActionState> finishedActions(RobotState state) {
		if (state.actionStates() == null) {
			return List.of();
		}
		return state.actionStates()
			.stream()
			.filter(action -> action != null && action.actionId() != null
					&& !TeleopSessions.ACTION_TYPES.contains(action.actionType())
					&& (FINISHED.equals(action.status()) || FAILED.equals(action.status())))
			.toList();
	}

}
