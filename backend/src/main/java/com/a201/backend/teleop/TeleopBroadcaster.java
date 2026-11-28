package com.a201.backend.teleop;

import static com.a201.backend.task.api.TaskResponse.kst;

import java.io.IOException;
import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Component;
import org.springframework.web.socket.CloseStatus;
import org.springframework.web.socket.TextMessage;
import org.springframework.web.socket.WebSocketSession;
import org.springframework.web.socket.adapter.NativeWebSocketSession;

import com.a201.backend.robot.RobotState;
import com.a201.backend.robot.RobotStateReceived;
import com.a201.backend.robot.RobotStateStore;
import com.a201.backend.robot.RobotStateStore.RobotSnapshot;
import com.a201.backend.robot.RobotTelemetryReceived;
import com.a201.backend.robot.RobotTeleopTelemetryReceived;

import jakarta.annotation.PreDestroy;
import tools.jackson.databind.DeserializationFeature;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 원격 조작 화면(/ws/teleop)에 로봇 소식을 보낸다: teleop.state, teleop.aim, teleop.joints (API 10.4).
 * 그 로봇을 보는 연결에만 보낸다. 보내는 방식은 /ws/control 의 ControlBroadcaster 와 같다:
 * 전용 스레드 하나가 순서대로 보내고, 받지 못하는 화면은 {@link #SEND_TIMEOUT_MILLIS} 뒤에 닫는다.
 * MQTT 콜백 스레드에서 불리므로 예외를 밖으로 내지 않는다.
 */
@Component
class TeleopBroadcaster {

	/** 메시지 형식 버전 (API 10.2 와 같다) */
	static final int VERSION = 1;

	static final long SEND_TIMEOUT_MILLIS = 2000;

	/** 공구 축 5Hz + 관절 10Hz + state 1Hz 가 {@link #SEND_TIMEOUT_MILLIS} 동안 쌓여도 넉넉하다 */
	static final int QUEUE_LIMIT = 1000;

	private static final String TOMCAT_SEND_TIMEOUT = "org.apache.tomcat.websocket.BLOCKING_SEND_TIMEOUT";

	/** 로봇이 보낸 telemetry 는 camelCase 다. 모르는 필드는 무시한다 */
	private static final JsonMapper ROBOT_JSON = JsonMapper.builder()
		.disable(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES)
		.build();

	private static final Logger log = LoggerFactory.getLogger(TeleopBroadcaster.class);

	/** 연결 ID → 연결과 그 연결이 보는 로봇. hello 를 보낸 연결만 넣는다 */
	private final Map<String, Listener> listeners = new ConcurrentHashMap<>();

	private final ThreadPoolExecutor sender = new ThreadPoolExecutor(1, 1, 0, TimeUnit.MILLISECONDS,
			new LinkedBlockingQueue<>(QUEUE_LIMIT), runnable -> {
				Thread thread = new Thread(runnable, "teleop-send");
				thread.setDaemon(true);
				return thread;
			});

	private final JsonMapper json;

	private final Clock clock;

	private final RobotStateStore store;

	TeleopBroadcaster(JsonMapper json, Clock clock, RobotStateStore store) {
		this.json = json;
		this.clock = clock;
		this.store = store;
	}

	/** 화면이 연결됐다. hello 와 지금 로봇 상태(있으면)를 먼저 보내고 목록에 넣는다 */
	void open(WebSocketSession session, String robotId) {
		limitSendTime(session);
		TextMessage hello = message("hello", new Hello(kst(clock.instant())));
		Optional<TextMessage> state = statePayload(robotId).map(payload -> message("teleop.state", payload));
		try {
			sender.execute(() -> {
				if (session.isOpen()) {
					listeners.put(session.getId(), new Listener(session, robotId));
					if (sendTo(session, hello)) {
						state.ifPresent(message -> sendTo(session, message));
					}
				}
			});
		}
		catch (RejectedExecutionException e) {
			log.warn("원격 조작 화면에 보낼 메시지가 {}개 넘게 쌓여 새 연결 {} 을 닫는다", QUEUE_LIMIT, session.getId());
			closeQuietly(session, CloseStatus.SERVICE_OVERLOAD);
		}
	}

	void close(WebSocketSession session) {
		listeners.remove(session.getId());
	}

	/** 로봇 state 를 받을 때 (1Hz 와 변화 시). 원격 조작 상태(규격 4.3)와 모드 */
	@EventListener
	void onState(RobotStateReceived received) {
		relay(received.robotId(), "teleop.state", () -> statePayload(received.robotId()));
	}

	/** 공구 축 (규격 4.7, 5Hz). 터치 위치 답은 TeleopSessions 가 받는다 */
	@EventListener
	void onTeleopTelemetry(RobotTeleopTelemetryReceived received) {
		if ("aim".equals(received.kind())) {
			relay(received.robotId(), "teleop.aim", () -> Optional.of(read(received.data(), Aim.class)));
		}
	}

	/** 관절 값 (규격 4.5, 10Hz) */
	@EventListener
	void onTelemetry(RobotTelemetryReceived received) {
		if ("joints".equals(received.kind())) {
			relay(received.robotId(), "teleop.joints", () -> Optional.of(read(received.data(), Joints.class)));
		}
	}

	private Optional<StatePayload> statePayload(String robotId) {
		return store.get(robotId)
			.map(RobotSnapshot::state)
			.map(state -> new StatePayload(robotId, state.mode(), state.teleop()));
	}

	private void relay(String robotId, String type, Supplier<Optional<?>> payload) {
		if (listeners.values().stream().noneMatch(listener -> listener.robotId().equals(robotId))) {
			return;
		}
		try {
			payload.get().ifPresent(value -> send(robotId, type, value));
		}
		catch (RuntimeException e) {
			log.warn("원격 조작 화면에 보낼 {} 를 만들지 못했다: {}", type, e.getMessage());
		}
	}

	private void send(String robotId, String type, Object payload) {
		try {
			TextMessage message = message(type, payload);
			sender.execute(() -> listeners.values()
				.stream()
				.filter(listener -> listener.robotId().equals(robotId))
				.forEach(listener -> sendTo(listener.session(), message)));
		}
		catch (RejectedExecutionException e) {
			if (!sender.isShutdown()) {
				log.warn("원격 조작 화면에 보낼 메시지가 {}개 넘게 쌓여 {} 를 버렸다", QUEUE_LIMIT, type);
			}
		}
	}

	/** @return 보냈으면 true. 못 보냈으면 그 연결을 닫고 목록에서 뺀다 */
	private boolean sendTo(WebSocketSession session, TextMessage message) {
		try {
			session.sendMessage(message);
			return true;
		}
		catch (IOException | RuntimeException e) {
			log.warn("원격 조작 화면 {} 에 보내지 못해 연결을 닫는다: {}", session.getId(), e.getMessage());
			listeners.remove(session.getId());
			closeQuietly(session, CloseStatus.SESSION_NOT_RELIABLE);
			return false;
		}
	}

	private static <T> T read(JsonNode data, Class<T> type) {
		return ROBOT_JSON.treeToValue(data, type);
	}

	private static void closeQuietly(WebSocketSession session, CloseStatus status) {
		try {
			session.close(status);
		}
		catch (IOException | RuntimeException ignored) {
			// 이미 끊긴 연결이다
		}
	}

	private static void limitSendTime(WebSocketSession session) {
		if (session instanceof NativeWebSocketSession nativeSession) {
			jakarta.websocket.Session container = nativeSession.getNativeSession(jakarta.websocket.Session.class);
			if (container != null) {
				container.getUserProperties().put(TOMCAT_SEND_TIMEOUT, SEND_TIMEOUT_MILLIS);
			}
		}
	}

	private TextMessage message(String type, Object payload) {
		return new TextMessage(json.writeValueAsString(new TeleopMessage(VERSION, type, kst(clock.instant()), payload)));
	}

	@PreDestroy
	void shutdown() {
		sender.shutdownNow();
	}

	private record Listener(WebSocketSession session, String robotId) {

	}

	/** 바깥 형식 (API 10.2 와 같다) */
	record TeleopMessage(int v, String type, OffsetDateTime ts, Object payload) {

	}

	record Hello(OffsetDateTime serverTime) {

	}

	/** teleop.state: 모드와 원격 조작 상태(규격 4.3). 원격 조작 중이 아니면 teleop 은 null */
	record StatePayload(String robotId, String mode, RobotState.Teleop teleop) {

	}

	/** teleop.aim (규격 4.7). 축이 표면과 만나지 않으면 hit 은 null */
	record Aim(Integer width, Integer height, List<Double> axisU, List<Double> axisV, Hit hit) {

	}

	/** 축이 표면과 만나는 화소와 TCP 에서 표면까지 거리 [m] */
	record Hit(Double u, Double v, Double distance) {

	}

	/** teleop.joints (규격 4.5). rad, rad/s */
	record Joints(List<String> names, List<Double> positions, List<Double> velocities) {

	}

}
