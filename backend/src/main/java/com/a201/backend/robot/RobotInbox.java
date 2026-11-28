package com.a201.backend.robot;

import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.a201.backend.task.EventHandling;
import com.a201.backend.task.RobotOrder;
import com.a201.backend.task.TaskService;

/**
 * 로봇 이벤트를 작업에 반영한다 (통신 규격 4.3, 6.2, task-state.md 6장).
 * <ul>
 * <li>받은 이벤트를 DB 에 남겨 eventId 로 중복을 거른다. 서버가 재시작해도 거른다.</li>
 * <li>ORDER_FINISHED 는 그 지시의 다른 이벤트를 eventCount 만큼 받은 뒤에 넘긴다. 모자라면 원문을 남겨 두고,
 * 남은 이벤트가 오거나 {@link #FINISH_WAIT} 가 지나면 넘긴다. 남겨 두므로 그 사이에 서버가 재시작해도 이어진다.
 * 남겨 둘 때 그 지시는 수락으로 본다 (통신 규격 6.1).</li>
 * </ul>
 * 잠금 순서: 기다리던 ORDER_FINISHED 행을 먼저, 작업 행을 나중에 잠근다. 이벤트 수신과 1초 확인이 같은 순서로 잠가야
 * 마지막 이벤트와 기다린 시간 만료가 겹쳐도 교착하지 않는다.
 * 이어서 보낼 지시는 돌려주기만 한다. 커밋한 뒤에 보내야 해서 발행은 부른 쪽({@link RobotLink})이 한다.
 * 작업의 다음 판단을 정하는 코드라 사람 리뷰 2인 대상이다 (Docs/AI_GUIDE.md 5장).
 */
@Service
@Transactional
class RobotInbox {

	/** ORDER_FINISHED 뒤에 남은 이벤트를 기다리는 시간 (통신 규격 4.3) */
	static final Duration FINISH_WAIT = Duration.ofSeconds(10);

	private static final Logger log = LoggerFactory.getLogger(RobotInbox.class);

	private final ReceivedRobotEventRepository events;

	private final TaskService taskService;

	private final RobotEventLogService eventLogs;

	RobotInbox(ReceivedRobotEventRepository events, TaskService taskService, RobotEventLogService eventLogs) {
		this.events = events;
		this.taskService = taskService;
		this.eventLogs = eventLogs;
	}

	/**
	 * 이벤트 1건을 받는다. 이미 받은 이벤트면 아무것도 하지 않는다.
	 *
	 * @return 작업이 이어서 로봇에 보낼 지시
	 */
	Optional<RobotOrder> receive(String robotId, RobotEvent event, Instant receivedAt) {
		if (events.existsById(event.eventId())) {
			log.info("이미 받은 이벤트 {} ({}, 지시 {}) 를 건너뛴다", event.eventId(), event.type(), event.orderId());
			return Optional.empty();
		}
		if (event.type() == RobotEventType.ORDER_FINISHED) {
			return receiveFinished(robotId, event, receivedAt);
		}
		events.save(new ReceivedRobotEvent(event, robotId, receivedAt, null));
		// 작업 행을 잠그기(apply) 전에 기다리던 ORDER_FINISHED 를 넘길지 정한다. 잠금 순서는 클래스 설명
		Optional<RobotEvent> released = releaseIfComplete(event.orderId());
		try {
			apply(robotId, event, receivedAt);
		}
		catch (InvalidRobotMessageException e) {
			// 받은 것으로는 남긴다. 그 지시의 eventCount 를 채워 ORDER_FINISHED 가 10초를 기다리지 않게 한다
			log.warn("로봇 {} 이벤트 {} ({}) 를 작업에 반영하지 못했다: {}", robotId, event.eventId(), event.type(),
					e.getMessage());
		}
		return released.flatMap(this::finish);
	}

	/**
	 * 기다린 시간이 다 된 ORDER_FINISHED 를 받은 이벤트만으로 넘긴다 (1초마다 {@link RobotTicker}).
	 *
	 * @return 이어서 보낼 지시와 그 지시를 받을 로봇
	 */
	List<NextOrder> releaseExpired(Instant now) {
		List<NextOrder> next = new ArrayList<>();
		for (ReceivedRobotEvent row : events
			.findByHeldPayloadIsNotNullAndReceivedAtLessThanEqualOrderByReceivedAt(now.minus(FINISH_WAIT))) {
			RobotEvent finished = heldEvent(row);
			if (events.release(row.getId()) == 1) {
				log.warn("지시 {} 의 이벤트를 {}건 중 {}건만 받고 {}초가 지나, 받은 것으로 판단한다", finished.orderId(),
						finished.eventCount(), events.countBeforeFinished(finished.orderId()), FINISH_WAIT.toSeconds());
				finish(finished).ifPresent(order -> next.add(new NextOrder(row.getRobotId(), order)));
			}
		}
		return next;
	}

	private Optional<RobotOrder> receiveFinished(String robotId, RobotEvent event, Instant receivedAt) {
		Integer expected = event.eventCount();
		long received = event.orderId() == null ? 0 : events.countBeforeFinished(event.orderId());
		if (expected != null && received < expected) {
			events.save(new ReceivedRobotEvent(event, robotId, receivedAt, event.body().toString()));
			log.info("지시 {} 의 이벤트를 {}건 중 {}건 받아, ORDER_FINISHED 를 남은 이벤트가 올 때까지 둔다", event.orderId(),
					expected, received);
			if (event.orderId() != null) {
				// 수락 state 와 남은 이벤트가 늦어도 응답 없음으로 멈추지 않게 한다
				taskService.recordFinishHeld(event.orderId());
			}
			return Optional.empty();
		}
		events.save(new ReceivedRobotEvent(event, robotId, receivedAt, null));
		return finish(event);
	}

	/**
	 * 기다리던 ORDER_FINISHED 가 있고 이제 이벤트를 다 받았으면 넘기는 쪽으로 정하고 돌려준다.
	 * 1초 확인이 먼저 정했으면 그 트랜잭션이 끝날 때까지 기다렸다가 빈 값을 돌려준다.
	 */
	private Optional<RobotEvent> releaseIfComplete(String orderId) {
		if (orderId == null) {
			return Optional.empty();
		}
		Optional<ReceivedRobotEvent> held = events.findFirstByOrderIdAndHeldPayloadIsNotNull(orderId);
		if (held.isEmpty()) {
			return Optional.empty();
		}
		RobotEvent finished = heldEvent(held.get());
		if (events.countBeforeFinished(orderId) < finished.eventCount() || events.release(held.get().getId()) != 1) {
			return Optional.empty();
		}
		return Optional.of(finished);
	}

	private void apply(String robotId, RobotEvent event, Instant receivedAt) {
		switch (event.type()) {
			case STEP_STARTED ->
				taskService.recordStepStarted(requireOrder(event), event.stepSeq(), event.action(), event.startedAt());
			case STEP_FINISHED -> taskService.recordStepFinished(requireOrder(event), event.stepReport());
			case INSPECTION_RESULT -> taskService.recordInspection(requireOrder(event), event.inspectionReport());
			case FASTEN_RESULT -> taskService.recordFasten(requireOrder(event), event.fastenReport());
			// 단계 결과는 STEP_FINISHED 로 반영한다
			case BIT_CHANGE_RESULT -> log.info("로봇 이벤트 {} (지시 {}): {}", event.type(), event.orderId(), event.body());
			// 작업 상태는 바꾸지 않고 기록만 한다. 정지로 작업을 멈출지는 R-1 답 뒤에 정한다
			case FAULT, STOP_ENTERED, STOP_CLEARED -> eventLogs.recordEvent(robotId, event, receivedAt);
			case ORDER_FINISHED -> throw new IllegalStateException("ORDER_FINISHED 는 receiveFinished 가 받는다");
		}
	}

	private Optional<RobotOrder> finish(RobotEvent finished) {
		if (finished.orderId() == null) {
			log.warn("orderId 가 없는 ORDER_FINISHED {} 를 넘기지 못했다: {}", finished.eventId(), finished.body());
			return Optional.empty();
		}
		EventHandling handling = taskService.finishOrder(finished.orderId(), finished.orderReport());
		return handling.nextOrder();
	}

	private static RobotEvent heldEvent(ReceivedRobotEvent row) {
		return RobotEvent.parse(row.getHeldPayload().getBytes(StandardCharsets.UTF_8));
	}

	/** 이어서 보낼 지시와 받을 로봇 */
	record NextOrder(String robotId, RobotOrder order) {

	}

	private static String requireOrder(RobotEvent event) {
		if (event.orderId() == null) {
			throw new InvalidRobotMessageException(event.type() + " 에 orderId 가 없다");
		}
		return event.orderId();
	}

}
