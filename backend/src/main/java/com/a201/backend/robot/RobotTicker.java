package com.a201.backend.robot;

import java.time.Clock;
import java.time.Instant;
import java.util.Optional;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import com.a201.backend.robot.RobotStateStore.RobotSnapshot;
import com.a201.backend.task.TaskService;

/**
 * 1초마다 시간이 걸린 일을 확인한다: 응답 없는 지시·즉시 명령(통신 규격 6.1), 기다리던 ORDER_FINISHED(4.3),
 * 오지 않는 끝 보고(6.4), 대기 작업 시작(task-state.md 10장).
 * 타이머를 메모리에 두지 않고 DB·최신 state 로 다시 판단하므로 서버가 재시작해도 이어진다.
 * 스케줄은 a201.robot.tick-enabled 로 끈다 ({@link RobotSchedulingConfig}). 테스트는 끄고 {@link #tick()} 을 직접 부른다.
 */
@Component
class RobotTicker {

	private static final Logger log = LoggerFactory.getLogger(RobotTicker.class);

	private final OrderResponseCheck responseCheck;

	private final InstantActionCheck actionCheck;

	private final OrderResultCheck resultCheck;

	private final RobotInbox inbox;

	private final TaskService taskService;

	private final RobotStateStore store;

	private final RobotPublisher publisher;

	private final BrokerConnection broker;

	private final Clock clock;

	private final String robotId;

	RobotTicker(OrderResponseCheck responseCheck, InstantActionCheck actionCheck, OrderResultCheck resultCheck,
			RobotInbox inbox, TaskService taskService, RobotStateStore store, RobotPublisher publisher,
			BrokerConnection broker, Clock clock, @Value("${a201.robot-id}") String robotId) {
		this.responseCheck = responseCheck;
		this.actionCheck = actionCheck;
		this.resultCheck = resultCheck;
		this.inbox = inbox;
		this.taskService = taskService;
		this.store = store;
		this.publisher = publisher;
		this.broker = broker;
		this.clock = clock;
		this.robotId = robotId;
	}

	@Scheduled(fixedDelay = 1000)
	void tick() {
		Instant now = clock.instant();
		run("응답 없는 지시 확인", () -> responseCheck.checkOverdue(now));
		run("응답 없는 즉시 명령 확인", () -> actionCheck.checkOverdue(now));
		run("기다리던 ORDER_FINISHED 넘기기", () -> releaseHeldFinishes(now));
		// 기다리던 ORDER_FINISHED 를 넘긴 뒤에 본다. 방금 끝 보고를 반영한 지시는 표시하지 않는다
		run("오지 않는 끝 보고 확인", () -> resultCheck.checkOverdue(now));
		run("대기 작업 시작", () -> startPending(now));
	}

	/**
	 * {@link RobotInbox#FINISH_WAIT} 동안 기다린 ORDER_FINISHED 를 받은 이벤트만으로 넘긴다.
	 * 서버가 브로커에 붙어 있고 붙은 지 {@link RobotInbox#FINISH_WAIT} 이 지났을 때만 한다. 끊겨 있거나 막 다시 붙었으면
	 * 남은 이벤트가 세션에 쌓여 있다가 곧 올 수 있어서다 (통신 규격 7장 세션 유지).
	 */
	private void releaseHeldFinishes(Instant now) {
		Optional<Instant> connectedAt = broker.connectedSince();
		if (connectedAt.isEmpty() || connectedAt.get().plus(RobotInbox.FINISH_WAIT).isAfter(now)) {
			return;
		}
		inbox.releaseExpired(now).forEach(next -> publisher.publishOrder(next.robotId(), next.order()));
	}

	/**
	 * 로봇이 연결돼 있고 mode 가 IDLE 이며 맡은 작업이 없으면 가장 오래된 대기 작업을 시작한다 (task-state.md 10장, 통신 규격 D-16).
	 * 서버가 브로커에 붙어 있지 않거나 붙은 지 {@link OrderResponseCheck#RESPONSE_TIMEOUT} 이 안 됐으면 시작하지 않는다.
	 * 메모리의 로봇 연결 상태가 낡았고, 끊긴 동안 쌓인 connection(CONNECTIONBROKEN 등)을 아직 받지 못했을 수 있다.
	 * 로봇이 다시 ONLINE 이 된 뒤 새 state 를 받기 전에도 시작하지 않는다. 그 전 IDLE 은 재시작해 아직 부팅 중인 로봇의
	 * 모습이 아닐 수 있다 (재개와 같은 기준, 통신 규격 6.4).
	 */
	private void startPending(Instant now) {
		Optional<Instant> connectedAt = broker.connectedSince();
		if (connectedAt.isEmpty() || connectedAt.get().plus(OrderResponseCheck.RESPONSE_TIMEOUT).isAfter(now)) {
			return;
		}
		boolean ready = store.get(robotId)
			.filter(snapshot -> snapshot.connected() && !snapshot.stateStale())
			.map(RobotSnapshot::state)
			.filter(state -> RobotState.IDLE.equals(state.mode()))
			.isPresent();
		if (ready) {
			taskService.startOldestPending(robotId).ifPresent(order -> publisher.publishOrder(robotId, order));
		}
	}

	/** 한 가지가 실패해도 나머지는 하고, 다음 틱에 다시 한다 */
	private static void run(String what, Runnable work) {
		try {
			work.run();
		}
		catch (RuntimeException e) {
			log.error("{} 에 실패했다", what, e);
		}
	}

}
