package com.a201.backend.control;

import static com.a201.backend.task.api.TaskResponse.kst;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Supplier;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Component;

import com.a201.backend.robot.RobotLinkChanged;
import com.a201.backend.robot.RobotStateReceived;
import com.a201.backend.robot.RobotStateStore;
import com.a201.backend.robot.RobotTelemetryReceived;
import com.a201.backend.task.TaskService;
import com.a201.backend.task.api.RobotStatusResponse;

import tools.jackson.databind.JsonNode;

/**
 * 로봇 소식을 관제 화면에 보낸다: robot.status, robot.link, robot.telemetry (API 10.2).
 * MQTT 콜백 스레드에서 불리므로 예외를 밖으로 내지 않는다. 밖으로 나가면 지시 확인 같은 로봇 처리가 멈춘다.
 */
@Component
class RobotRelay {

	/** telemetry 는 종류마다 이 간격에 하나만 보낸다. 초당 최대 10회 (API 10.2 BE 제안) */
	static final Duration TELEMETRY_INTERVAL = Duration.ofMillis(100);

	private static final Logger log = LoggerFactory.getLogger(RobotRelay.class);

	private final ControlBroadcaster broadcaster;

	private final RobotStateStore store;

	private final TaskService taskService;

	private final Clock clock;

	/** 로봇/종류 → 마지막으로 보낸 시각 */
	private final Map<String, Instant> lastTelemetry = new ConcurrentHashMap<>();

	RobotRelay(ControlBroadcaster broadcaster, RobotStateStore store, TaskService taskService, Clock clock) {
		this.broadcaster = broadcaster;
		this.store = store;
		this.taskService = taskService;
		this.clock = clock;
	}

	/** state 를 받을 때마다 API 8.1 과 같은 내용을 보낸다 */
	@EventListener
	void onState(RobotStateReceived received) {
		relay("robot.status",
				() -> store.get(received.robotId()).map(snapshot -> RobotStatusResponse.of(snapshot, taskService)));
	}

	@EventListener
	void onLink(RobotLinkChanged changed) {
		relay("robot.link", () -> store.get(changed.robotId())
			.map(snapshot -> new Link(snapshot.robotId(), snapshot.connected(), kst(snapshot.lastSeenAt()))));
	}

	@EventListener
	void onTelemetry(RobotTelemetryReceived received) {
		relay("robot.telemetry", () -> due(received.robotId(), received.kind())
				? Optional.of(new Telemetry(received.robotId(), received.kind(), received.data()))
				: Optional.empty());
	}

	/** 같은 로봇·종류를 {@link #TELEMETRY_INTERVAL} 안에 이미 보냈으면 false. 시계가 뒤로 가면 보낸다 */
	private boolean due(String robotId, String kind) {
		Instant now = clock.instant();
		String key = robotId + "/" + kind;
		Instant last = lastTelemetry.get(key);
		if (last != null && !now.isBefore(last) && now.isBefore(last.plus(TELEMETRY_INTERVAL))) {
			return false;
		}
		lastTelemetry.put(key, now);
		return true;
	}

	private void relay(String type, Supplier<Optional<?>> payload) {
		if (!broadcaster.hasListeners()) {
			return;
		}
		try {
			payload.get().ifPresent(value -> broadcaster.send(type, value));
		}
		catch (RuntimeException e) {
			log.error("관제 화면에 보낼 {} 를 만들지 못했다", type, e);
		}
	}

	/** robot.link (API 10.2) */
	record Link(String robotId, boolean connected, OffsetDateTime lastSeenAt) {

	}

	/** robot.telemetry (API 10.2). data 는 로봇이 보낸 JSON 그대로다 (필드 이름도 바꾸지 않는다) */
	record Telemetry(String robotId, String kind, JsonNode data) {

	}

}
