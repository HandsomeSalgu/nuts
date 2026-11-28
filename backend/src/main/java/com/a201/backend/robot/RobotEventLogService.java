package com.a201.backend.robot;

import java.time.Instant;
import java.util.ArrayList;
import java.util.EnumSet;
import java.util.List;
import java.util.Optional;
import java.util.Set;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.a201.backend.task.Task;
import com.a201.backend.task.TaskService;

/**
 * 로봇 연결·정지·고장 기록 (ERD 5.2 robot_event, API 8.3 2차). 작업 상태와 상관없이 남긴다.
 * 작업은 이벤트에 지시(orderId)가 있으면 그 지시의 작업, 없으면 받은 때 그 로봇이 맡고 있는 작업을 붙인다.
 * 작업이 없을 때나 이미 멈춘 작업에 들어온 정지도 남는다 (task-state.md 9장 3번).
 * 기록만 한다. 끊김·정지로 작업을 멈출지는 R-1·R-2 답 뒤에 사람이 정한다.
 */
@Service
@Transactional
public class RobotEventLogService {

	private static final Set<RobotEventLogType> LINK_TYPES = EnumSet.of(RobotEventLogType.CONNECTED,
			RobotEventLogType.DISCONNECTED);

	private static final Logger log = LoggerFactory.getLogger(RobotEventLogService.class);

	private final RobotEventLogRepository logs;

	private final TaskService taskService;

	RobotEventLogService(RobotEventLogRepository logs, TaskService taskService) {
		this.logs = logs;
		this.taskService = taskService;
	}

	/**
	 * 로봇 connection 을 받았다 (통신 규격 4.1). connection 은 retain 이라 서버가 다시 붙으면 같은 값을 또 받으므로,
	 * 그 로봇의 마지막 연결 기록과 같으면 남기지 않는다. 서버가 재시작해도 DB 기록과 비교한다.
	 *
	 * @param ts 로봇이 보낸 시각 (epoch ms). Last Will 은 로봇이 접속할 때 맡겨 둔 메시지라 접속한 때다
	 */
	void recordConnection(String robotId, String connectionState, Long ts, Instant receivedAt) {
		RobotEventLogType type = switch (connectionState) {
			case RobotPublisher.ONLINE -> RobotEventLogType.CONNECTED;
			case RobotPublisher.OFFLINE, RobotPublisher.CONNECTION_BROKEN -> RobotEventLogType.DISCONNECTED;
			default -> null;
		};
		if (type == null) {
			log.warn("로봇 {} 의 모르는 연결 상태 {} 는 기록하지 않는다", robotId, connectionState);
			return;
		}
		Optional<RobotEventLog> last = logs.findFirstByRobotIdAndTypeInOrderByIdDesc(robotId, LINK_TYPES);
		if (last.isPresent() && last.get().getType() == type) {
			return;
		}
		Instant occurredAt = ts == null || RobotPublisher.CONNECTION_BROKEN.equals(connectionState) ? receivedAt
				: Instant.ofEpochMilli(ts);
		save(robotId, taskInProgress(robotId), type, connectionState, occurredAt, receivedAt);
	}

	/**
	 * 로봇 event 의 STOP_ENTERED·STOP_CLEARED·FAULT (통신 규격 4.3). 같은 이벤트를 다시 받는 것은 부른 쪽({@link RobotInbox})이
	 * eventId 로 거른다.
	 */
	void recordEvent(String robotId, RobotEvent event, Instant receivedAt) {
		RobotEventLogType type;
		String detail;
		switch (event.type()) {
			case STOP_ENTERED -> {
				type = RobotEventLogType.STOP_ENTERED;
				detail = event.stopSource();
			}
			case STOP_CLEARED -> {
				type = RobotEventLogType.STOP_CLEARED;
				detail = event.stopSource();
			}
			case FAULT -> {
				type = RobotEventLogType.FAULT;
				detail = event.faultSummary();
			}
			default -> throw new IllegalArgumentException(event.type() + " 는 연결·정지 기록이 아니다");
		}
		Instant sentAt = event.sentAt();
		// 재연결 뒤 쌓였다가 늦게 온 이벤트도 그 지시의 작업에 붙인다 (2026-11-03 결정)
		Long taskId = Optional.ofNullable(event.orderId())
			.flatMap(taskService::findTaskIdByOrderId)
			.orElseGet(() -> taskInProgress(robotId));
		save(robotId, taskId, type, detail, sentAt == null ? receivedAt : sentAt, receivedAt);
	}

	/** 그 로봇의 기록. 일어난 시각이 from 이상, to 미만이고 null 이면 조건 없음 (API 8.3) */
	@Transactional(readOnly = true)
	public Page<RobotEventLog> find(String robotId, Instant from, Instant to, Pageable pageable) {
		List<Specification<RobotEventLog>> conditions = new ArrayList<>();
		conditions.add((event, query, cb) -> cb.equal(event.get("robotId"), robotId));
		if (from != null) {
			conditions.add((event, query, cb) -> cb.greaterThanOrEqualTo(event.<Instant>get("occurredAt"), from));
		}
		if (to != null) {
			conditions.add((event, query, cb) -> cb.lessThan(event.<Instant>get("occurredAt"), to));
		}
		return logs.findAll(Specification.allOf(conditions), pageable);
	}

	/** 받은 때 그 로봇이 맡고 있는 작업 (RUNNING·HALTED). 없으면 null */
	private Long taskInProgress(String robotId) {
		return taskService.findInProgress(robotId).map(Task::getId).orElse(null);
	}

	private void save(String robotId, Long taskId, RobotEventLogType type, String detail, Instant occurredAt,
			Instant receivedAt) {
		logs.save(new RobotEventLog(robotId, taskId, type, detail, occurredAt, receivedAt));
		log.info("로봇 {} {} ({}), 작업 {}", robotId, type, detail, taskId);
	}

}
