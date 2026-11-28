package com.a201.backend.robot;

import java.io.IOException;
import java.net.URI;
import java.time.Duration;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeUnit;

import org.springframework.web.socket.TextMessage;
import org.springframework.web.socket.WebSocketHttpHeaders;
import org.springframework.web.socket.WebSocketSession;
import org.springframework.web.socket.client.standard.StandardWebSocketClient;
import org.springframework.web.socket.handler.TextWebSocketHandler;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 테스트에서 관제 화면 노릇을 하는 WebSocket 클라이언트 (/ws/control). 받은 메시지를 모두 순서대로 남겨 둔다.
 * {@link #next(String)} 은 종류마다 아직 꺼내지 않은 다음 메시지를 준다. 다른 종류는 건너뛰지 않고 그대로 둔다.
 */
final class ControlClient implements AutoCloseable {

	static final Duration WAIT = Duration.ofSeconds(5);

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private final List<JsonNode> received = new ArrayList<>();

	/** 종류 → 마지막으로 꺼낸 메시지의 위치 */
	private final Map<String, Integer> cursors = new HashMap<>();

	private final WebSocketSession session;

	private ControlClient(int port, String path, String origin, String cookie) throws Exception {
		WebSocketHttpHeaders headers = new WebSocketHttpHeaders();
		if (origin != null) {
			headers.setOrigin(origin);
		}
		if (cookie != null) {
			headers.add("Cookie", cookie);
		}
		session = new StandardWebSocketClient().execute(new TextWebSocketHandler() {

			@Override
			protected void handleTextMessage(WebSocketSession session, TextMessage message) {
				synchronized (received) {
					received.add(JSON.readTree(message.getPayload()));
					received.notifyAll();
				}
			}

		}, headers, URI.create("ws://localhost:" + port + path)).get(WAIT.toMillis(), TimeUnit.MILLISECONDS);
	}

	/**
	 * @param origin 비우면 Origin 헤더 없이 붙는다 (같은 출처로 본다)
	 * @param cookie 로그인한 세션 쿠키 (API 9.1). 비우면 로그인하지 않은 채로 붙는다
	 */
	static ControlClient connect(int port, String origin, String cookie) throws Exception {
		return new ControlClient(port, "/ws/control", origin, cookie);
	}

	/** 다른 경로(예: /ws/teleop?robot_id=mm-01, API 10.4)에 붙는다 */
	static ControlClient connect(int port, String path, String origin, String cookie) throws Exception {
		return new ControlClient(port, path, origin, cookie);
	}

	/** 화면 → 서버 메시지를 보낸다 (/ws/teleop 의 teleop.command) */
	void send(String json) throws IOException {
		session.sendMessage(new TextMessage(json));
	}

	/** 받은 첫 메시지. 시간 안에 없으면 실패 */
	JsonNode first() throws InterruptedException {
		return await(WAIT, () -> received.isEmpty() ? null : received.get(0), "아무 메시지");
	}

	/** 이 종류에서 아직 꺼내지 않은 다음 메시지. 시간 안에 없으면 실패 */
	JsonNode next(String type) throws InterruptedException {
		return await(WAIT, () -> take(type), type);
	}

	/** 이 종류에서 꺼내지 않은 메시지가 시간 안에 오지 않는지 확인한다 */
	void assertNone(String type, Duration within) throws InterruptedException {
		Thread.sleep(within.toMillis());
		synchronized (received) {
			JsonNode unexpected = take(type);
			if (unexpected != null) {
				throw new AssertionError(type + " 가 오지 않아야 하는데 왔다: " + unexpected);
			}
		}
	}

	boolean isOpen() {
		return session.isOpen();
	}

	private JsonNode await(Duration timeout, java.util.function.Supplier<JsonNode> find, String what)
			throws InterruptedException {
		long deadline = System.nanoTime() + timeout.toNanos();
		synchronized (received) {
			while (true) {
				JsonNode found = find.get();
				if (found != null) {
					return found;
				}
				long left = TimeUnit.NANOSECONDS.toMillis(deadline - System.nanoTime());
				if (left <= 0) {
					throw new AssertionError(timeout.toSeconds() + "초 안에 " + what + " 를 받지 못했다. 받은 것: " + received);
				}
				received.wait(left);
			}
		}
	}

	/** received 를 잠근 채로 부른다 */
	private JsonNode take(String type) {
		int from = cursors.getOrDefault(type, -1) + 1;
		for (int i = from; i < received.size(); i++) {
			if (type.equals(received.get(i).get("type").asString())) {
				cursors.put(type, i);
				return received.get(i);
			}
		}
		return null;
	}

	@Override
	public void close() {
		try {
			session.close();
		}
		catch (IOException ignored) {
			// 이미 닫혔다
		}
	}

}
