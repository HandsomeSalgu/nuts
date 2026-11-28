package com.a201.backend.control;

import static com.a201.backend.task.api.TaskResponse.kst;

import java.io.IOException;
import java.time.Clock;
import java.time.OffsetDateTime;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.socket.CloseStatus;
import org.springframework.web.socket.TextMessage;
import org.springframework.web.socket.WebSocketSession;
import org.springframework.web.socket.adapter.NativeWebSocketSession;

import jakarta.annotation.PreDestroy;
import tools.jackson.databind.json.JsonMapper;

/**
 * 관제 화면(/ws/control)에 실시간 메시지를 보낸다 (API 10장).
 * 진동·이상 이벤트(-102)와 중단·재개 결과도 {@link #send} 로 보낸다.
 * <ul>
 * <li>메시지는 ack 없이 보낸다. 화면은 같은 종류의 가장 최근 값만 쓰고, 다시 연결하면 HTTP API 로 현재 상태를 읽는다 (API 10.1).</li>
 * <li>MQTT 콜백 스레드와 트랜잭션 안에서도 부르므로, 실제 전송은 전용 스레드 하나가 순서대로 한다. 부른 쪽은 기다리지 않는다.</li>
 * <li>화면 하나가 받지 못하면 {@link #SEND_TIMEOUT_MILLIS} 뒤에 그 연결만 닫는다. 그동안 쌓인 메시지가
 * {@link #QUEUE_LIMIT} 를 넘으면 새 메시지를 버리고, 새로 연결한 화면은 닫아 다시 연결하게 한다.</li>
 * <li>실패해도 예외를 밖으로 내지 않는다.</li>
 * </ul>
 */
@Component
public class ControlBroadcaster {

	/** 메시지 형식 버전 (API 10.2) */
	static final int VERSION = 1;

	/** 화면 하나에 메시지 하나를 보내는 데 이보다 오래 걸리면 그 연결을 닫는다 (Tomcat 기본은 20초) */
	static final long SEND_TIMEOUT_MILLIS = 2000;

	/** 보내지 못하고 기다리는 메시지 수. telemetry(초당 30개)가 {@link #SEND_TIMEOUT_MILLIS} 동안 쌓여도 넉넉하다 */
	static final int QUEUE_LIMIT = 1000;

	/** Tomcat 이 한 번 보내기를 기다리는 시간 (org.apache.tomcat.websocket.Constants.BLOCKING_SEND_TIMEOUT_PROPERTY) */
	private static final String TOMCAT_SEND_TIMEOUT = "org.apache.tomcat.websocket.BLOCKING_SEND_TIMEOUT";

	private static final Logger log = LoggerFactory.getLogger(ControlBroadcaster.class);

	/** 세션 ID → 세션. hello 를 보낸 세션만 넣는다 */
	private final Map<String, WebSocketSession> sessions = new ConcurrentHashMap<>();

	/** 대기열이 차면 {@link RejectedExecutionException} 을 낸다. 부른 쪽이 메시지면 버리고, 새 연결이면 닫는다 */
	private final ThreadPoolExecutor sender = new ThreadPoolExecutor(1, 1, 0, TimeUnit.MILLISECONDS,
			new LinkedBlockingQueue<>(QUEUE_LIMIT), runnable -> {
				Thread thread = new Thread(runnable, "control-send");
				thread.setDaemon(true);
				return thread;
			});

	private final JsonMapper json;

	private final Clock clock;

	ControlBroadcaster(JsonMapper json, Clock clock) {
		this.json = json;
		this.clock = clock;
	}

	/** 연결된 화면이 있는지. 없으면 보낼 내용을 만들지 않아도 된다 */
	public boolean hasListeners() {
		return !sessions.isEmpty();
	}

	/**
	 * 연결된 모든 화면에 보낸다. 보낸 것을 기다리지 않는다.
	 *
	 * @param type    API 10.2 의 type (예: equipment.vibration)
	 * @param payload JSON 으로 바꿀 값. 필드 이름은 snake_case, 시각은 KST 로 나간다 (API 2.2)
	 */
	public void send(String type, Object payload) {
		if (sessions.isEmpty()) {
			return;
		}
		try {
			TextMessage message = message(type, payload);
			sender.execute(() -> sessions.values().forEach(session -> sendTo(session, message)));
		}
		catch (RejectedExecutionException e) {
			// 서버를 끄는 중이면 보낼 곳이 없다
			if (!sender.isShutdown()) {
				log.warn("관제 화면에 보낼 메시지가 {}개 넘게 쌓여 {} 를 버렸다", QUEUE_LIMIT, type);
			}
		}
		catch (RuntimeException e) {
			log.error("관제 화면에 {} 를 보내지 못했다", type, e);
		}
	}

	/**
	 * 화면이 연결됐다. 목록에 넣고 hello 를 보내는 것을 전송 스레드에서 한 번에 해서, hello 가 늘 첫 메시지가 되게 한다.
	 * 앞서 맡긴 메시지는 이 화면에 가지 않고, 화면이 hello 를 받은 뒤에 생긴 메시지는 빠짐없이 간다.
	 * 대기열이 차서 맡기지 못하면 목록에 넣지 못한 채 열려 있게 되므로, 닫아서 화면이 다시 연결하게 한다 (1013).
	 */
	void open(WebSocketSession session) {
		limitSendTime(session);
		TextMessage hello = message("hello", new Hello(kst(clock.instant())));
		try {
			sender.execute(() -> {
				if (session.isOpen()) {
					sessions.put(session.getId(), session);
					sendTo(session, hello);
				}
			});
		}
		catch (RejectedExecutionException e) {
			log.warn("관제 화면에 보낼 메시지가 {}개 넘게 쌓여 새 연결 {} 을 닫는다", QUEUE_LIMIT, session.getId());
			closeQuietly(session, CloseStatus.SERVICE_OVERLOAD);
		}
	}

	/** 화면 연결이 끊겼다 */
	void close(WebSocketSession session) {
		sessions.remove(session.getId());
	}

	/** @return 보냈으면 true. 못 보냈으면 그 연결을 닫고 목록에서 뺀다 */
	private boolean sendTo(WebSocketSession session, TextMessage message) {
		try {
			session.sendMessage(message);
			return true;
		}
		catch (IOException | RuntimeException e) {
			log.warn("관제 화면 {} 에 보내지 못해 연결을 닫는다: {}", session.getId(), e.getMessage());
			sessions.remove(session.getId());
			closeQuietly(session, CloseStatus.SESSION_NOT_RELIABLE);
			return false;
		}
	}

	private static void closeQuietly(WebSocketSession session, CloseStatus status) {
		try {
			session.close(status);
		}
		catch (IOException | RuntimeException ignored) {
			// 이미 끊긴 연결이다
		}
	}

	/** 받지 않는 화면 때문에 전송 스레드가 Tomcat 기본 20초 동안 멈추지 않게 한다 */
	private static void limitSendTime(WebSocketSession session) {
		if (session instanceof NativeWebSocketSession nativeSession) {
			jakarta.websocket.Session container = nativeSession.getNativeSession(jakarta.websocket.Session.class);
			if (container != null) {
				container.getUserProperties().put(TOMCAT_SEND_TIMEOUT, SEND_TIMEOUT_MILLIS);
			}
		}
	}

	private TextMessage message(String type, Object payload) {
		return new TextMessage(json.writeValueAsString(new ControlMessage(VERSION, type, kst(clock.instant()), payload)));
	}

	@PreDestroy
	void shutdown() {
		sender.shutdownNow();
	}

	/** 모든 메시지의 바깥 형식 (API 10.2) */
	record ControlMessage(int v, String type, OffsetDateTime ts, Object payload) {

	}

	record Hello(OffsetDateTime serverTime) {

	}

}
