package com.a201.backend.robot;

import java.time.Duration;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;

import org.eclipse.paho.mqttv5.client.IMqttToken;
import org.eclipse.paho.mqttv5.client.MqttAsyncClient;
import org.eclipse.paho.mqttv5.client.MqttCallback;
import org.eclipse.paho.mqttv5.client.MqttConnectionOptions;
import org.eclipse.paho.mqttv5.client.MqttDisconnectResponse;
import org.eclipse.paho.mqttv5.client.persist.MemoryPersistence;
import org.eclipse.paho.mqttv5.common.MqttException;
import org.eclipse.paho.mqttv5.common.MqttMessage;
import org.eclipse.paho.mqttv5.common.MqttSubscription;
import org.eclipse.paho.mqttv5.common.packet.MqttProperties;

import tools.jackson.databind.JsonNode;

/**
 * 테스트에서 로봇 노릇을 하는 MQTT 클라이언트. 통신 규격 4장 형식으로 connection·state·event·telemetry 를 보내고,
 * 서버가 보낸 order·instantActions 와 서버 연결 알림을 받아 둔다.
 */
final class FakeRobot implements AutoCloseable {

	static final String ROBOT_ID = "mm-01";

	private static final long WAIT_MILLIS = 5000;

	/** 서버가 처리했는지 알아보려고 state 마다 다른 ts 를 넣는다 */
	private static final AtomicLong TS = new AtomicLong(1_792_022_400_000L);

	private final MqttAsyncClient client;

	private final BlockingQueue<Received> received = new LinkedBlockingQueue<>();

	FakeRobot(String brokerUrl) throws MqttException {
		client = new MqttAsyncClient(brokerUrl, "fake-robot-" + UUID.randomUUID(), new MemoryPersistence());
		client.setCallback(new Callback());
		MqttConnectionOptions options = new MqttConnectionOptions();
		options.setCleanStart(true);
		client.connect(options).waitForCompletion(WAIT_MILLIS);
		client.subscribe(new MqttSubscription[] { new MqttSubscription(RobotTopics.order(ROBOT_ID), 1),
				new MqttSubscription(RobotTopics.instantActions(ROBOT_ID), 1),
				new MqttSubscription(RobotTopics.SERVER_CONNECTION, 1),
				new MqttSubscription(RobotTopics.teleop(ROBOT_ID), 0),
				new MqttSubscription(RobotTopics.teleopLocate(ROBOT_ID), 0) })
			.waitForCompletion(WAIT_MILLIS);
	}

	void connection(String connectionState) {
		publish("connection", fields("connectionState", connectionState), true);
	}

	/**
	 * state 를 보낸다. 값이 없는 필드는 null 로 보낸다.
	 *
	 * @return 보낸 ts. 서버가 이 state 를 받았는지 확인할 때 쓴다
	 */
	long state(String mode, String orderId, String orderState, String rejectedOrderId, String rejectReason) {
		Map<String, Object> rejected = rejectedOrderId == null ? null
				: fields("orderId", rejectedOrderId, "reason", rejectReason);
		return state(fields("mode", mode, "orderId", orderId, "orderState", orderState, "rejectedOrder", rejected,
				"stepSeq", null, "stepAction", null, "bitId", null, "errors", List.of()));
	}

	/**
	 * 즉시 명령 결과(actionStates)를 담아 state 를 보낸다 (통신 규격 4.2, 4.5).
	 *
	 * @param actionStates {@link #action} 으로 만든 항목
	 * @return 보낸 ts
	 */
	long state(String mode, String orderId, String orderState, List<Map<String, Object>> actionStates) {
		return state(fields("mode", mode, "orderId", orderId, "orderState", orderState, "rejectedOrder", null,
				"stepSeq", null, "stepAction", null, "bitId", null, "errors", List.of(), "actionStates", actionStates));
	}

	/** actionStates 항목 하나. status: RUNNING, FINISHED, FAILED */
	static Map<String, Object> action(String actionId, String actionType, String status, String reason) {
		return fields("actionId", actionId, "actionType", actionType, "status", status, "reason", reason);
	}

	/**
	 * 필드를 정해서 state 를 보낸다.
	 *
	 * @return 보낸 ts
	 */
	long state(Map<String, Object> fields) {
		long ts = TS.incrementAndGet();
		Map<String, Object> state = fields("ts", ts);
		state.putAll(fields);
		publish("state", state, true);
		return ts;
	}

	/**
	 * telemetry 를 QoS 0 으로 보낸다 (통신 규격 3장).
	 *
	 * @return 보낸 메시지 그대로
	 */
	JsonNode telemetry(String kind, Map<String, Object> fields) {
		Map<String, Object> message = fields("schemaVersion", "1.0", "ts", TS.incrementAndGet(), "robotId", ROBOT_ID);
		message.putAll(fields);
		byte[] payload = RobotMessages.write(message);
		try {
			client.publish("mm/v1/" + ROBOT_ID + "/telemetry/" + kind,
					new MqttMessage(payload, 0, false, new MqttProperties()))
				.waitForCompletion(WAIT_MILLIS);
		}
		catch (MqttException e) {
			throw new IllegalStateException(e);
		}
		return RobotMessages.JSON.readTree(payload);
	}

	/** 원문 그대로 보낸다 (토픽만 정한다) */
	void raw(String topic, String json) {
		try {
			client.publish(topic, json.getBytes(java.nio.charset.StandardCharsets.UTF_8), 1, false)
				.waitForCompletion(WAIT_MILLIS);
		}
		catch (MqttException e) {
			throw new IllegalStateException(e);
		}
	}

	/**
	 * 이벤트를 보낸다.
	 *
	 * @return eventId
	 */
	String event(String type, String orderId, Object... more) {
		String eventId = UUID.randomUUID().toString();
		event(eventId, type, orderId, more);
		return eventId;
	}

	/** eventId 를 정해서 보낸다 (같은 이벤트를 다시 보낼 때) */
	void event(String eventId, String type, String orderId, Object... more) {
		Map<String, Object> event = fields("eventId", eventId, "type", type, "orderId", orderId, "workOrderId",
				orderId == null ? null : "wo-" + orderId.split("-")[1]);
		event.putAll(fields(more));
		publish("event", event, false);
	}

	/** 서버가 보낸 다음 지시. 시간 안에 없으면 null */
	Received nextOrder(Duration timeout) throws InterruptedException {
		return next(RobotTopics.order(ROBOT_ID), timeout);
	}

	/** 서버가 보낸 다음 즉시 명령. 시간 안에 없으면 null */
	Received nextInstantAction(Duration timeout) throws InterruptedException {
		return next(RobotTopics.instantActions(ROBOT_ID), timeout);
	}

	/** 서버가 보낸 다음 원격 조작 명령 (원격 조작 규격 4.2). 시간 안에 없으면 null */
	Received nextTeleop(Duration timeout) throws InterruptedException {
		return next(RobotTopics.teleop(ROBOT_ID), timeout);
	}

	/** 서버가 보낸 다음 터치 위치 요청 (원격 조작 규격 4.6). 시간 안에 없으면 null */
	Received nextLocate(Duration timeout) throws InterruptedException {
		return next(RobotTopics.teleopLocate(ROBOT_ID), timeout);
	}

	/** 서버 연결 알림 (retain 이라 구독하면 바로 온다). 시간 안에 없으면 null */
	Received nextServerConnection(Duration timeout) throws InterruptedException {
		return next(RobotTopics.SERVER_CONNECTION, timeout);
	}

	private Received next(String topic, Duration timeout) throws InterruptedException {
		long deadline = System.nanoTime() + timeout.toNanos();
		List<Received> others = new ArrayList<>();
		try {
			while (true) {
				long left = deadline - System.nanoTime();
				Received message = left <= 0 ? null : received.poll(left, TimeUnit.NANOSECONDS);
				if (message == null || message.topic().equals(topic)) {
					return message;
				}
				others.add(message);
			}
		}
		finally {
			received.addAll(others);
		}
	}

	private void publish(String kind, Map<String, Object> body, boolean retained) {
		Map<String, Object> message = fields("schemaVersion", "1.0", "ts", TS.incrementAndGet(), "robotId", ROBOT_ID);
		message.putAll(body);
		try {
			IMqttToken token = client.publish("mm/v1/" + ROBOT_ID + "/" + kind,
					new MqttMessage(RobotMessages.write(message), 1, retained, new MqttProperties()));
			token.waitForCompletion(WAIT_MILLIS);
		}
		catch (MqttException e) {
			throw new IllegalStateException(e);
		}
	}

	/** 이름과 값을 번갈아 받아 순서가 있는 맵을 만든다. null 값도 넣는다 */
	static Map<String, Object> fields(Object... namesAndValues) {
		Map<String, Object> fields = new LinkedHashMap<>();
		for (int i = 0; i < namesAndValues.length; i += 2) {
			fields.put((String) namesAndValues[i], namesAndValues[i + 1]);
		}
		return fields;
	}

	@Override
	public void close() throws MqttException {
		client.disconnect().waitForCompletion(WAIT_MILLIS);
		client.close();
	}

	record Received(String topic, MqttMessage message) {

		JsonNode json() {
			return RobotMessages.JSON.readTree(message.getPayload());
		}

	}

	private final class Callback implements MqttCallback {

		@Override
		public void messageArrived(String topic, MqttMessage message) {
			received.add(new Received(topic, message));
		}

		@Override
		public void disconnected(MqttDisconnectResponse response) {
		}

		@Override
		public void mqttErrorOccurred(MqttException exception) {
		}

		@Override
		public void deliveryComplete(IMqttToken token) {
		}

		@Override
		public void connectComplete(boolean reconnect, String serverUri) {
		}

		@Override
		public void authPacketArrived(int reasonCode, MqttProperties properties) {
		}

	}

}
