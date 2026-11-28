package com.a201.backend.robot;

import java.time.Clock;
import java.time.Instant;
import java.util.Arrays;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

import org.eclipse.paho.mqttv5.client.IMqttAsyncClient;
import org.eclipse.paho.mqttv5.client.IMqttToken;
import org.eclipse.paho.mqttv5.client.MqttActionListener;
import org.eclipse.paho.mqttv5.client.MqttConnectionOptions;
import org.eclipse.paho.mqttv5.common.MqttException;
import org.eclipse.paho.mqttv5.common.MqttMessage;
import org.eclipse.paho.mqttv5.common.MqttSubscription;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.context.SmartLifecycle;
import org.springframework.integration.mqtt.core.ClientManager;
import org.springframework.stereotype.Component;

import com.a201.backend.robot.RobotMessages.Connection;
import com.a201.backend.robot.RobotStateStore.RobotSnapshot;
import com.a201.backend.robot.RobotTopics.Topic;

import jakarta.annotation.PostConstruct;

/**
 * 로봇–서버 MQTT 연결의 서버 쪽. 로봇 메시지를 종류별로 나눠 처리하고, 작업이 돌려준 지시를 커밋한 뒤 보낸다.
 * <ul>
 * <li>메시지는 MQTT 콜백 스레드 하나에서 받은 순서대로 처리하고, 콜백이 끝나면 Paho 가 브로커에 받았다고 알린다(PUBACK).</li>
 * <li>콜백에서 예외가 나가면 Paho 가 연결을 끊으므로, 모든 예외를 잡아 로그만 남긴다.
 * 그래서 처리하다 실패한 이벤트(DB 오류 등)도 PUBACK 되고 로봇이 다시 보내지 않는다.</li>
 * <li>로봇 등록 전까지는 설정(a201.robot-id)의 로봇만 받는다.</li>
 * <li>state 를 받거나 연결 상태가 바뀌면 관제 실시간 전송에 알린다 ({@link RobotStateReceived},
 * {@link RobotLinkChanged}). telemetry 는 {@link RobotTelemetryLink} 가 따로 받는다.</li>
 * <li>연결 상태가 바뀌면 robot_event 에 남긴다 ({@link RobotEventLogService} 2차).</li>
 * </ul>
 */
@Component
class RobotLink implements SmartLifecycle {

	/** 브로커 연결을 관리하는 쪽(phase 0)보다 먼저 멈춰서, 끊기 전에 OFFLINE 을 보낸다 */
	private static final int PHASE = 100;

	private static final long OFFLINE_WAIT_MILLIS = 2000;

	private static final int QOS = 1;

	private static final Logger log = LoggerFactory.getLogger(RobotLink.class);

	private final ClientManager<IMqttAsyncClient, MqttConnectionOptions> clientManager;

	private final RobotStateStore store;

	private final RobotInbox inbox;

	private final OrderResponseCheck responseCheck;

	private final InstantActionCheck actionCheck;

	private final HaltedOrderCheck haltedCheck;

	private final OrderResultCheck resultCheck;

	private final RobotEventLogService eventLogs;

	private final RobotPublisher publisher;

	private final BrokerConnection broker;

	private final ApplicationEventPublisher events;

	private final Clock clock;

	private final String robotId;

	private final Set<String> unknownRobots = ConcurrentHashMap.newKeySet();

	private volatile boolean running;

	RobotLink(ClientManager<IMqttAsyncClient, MqttConnectionOptions> clientManager, RobotStateStore store,
			RobotInbox inbox, OrderResponseCheck responseCheck, InstantActionCheck actionCheck,
			HaltedOrderCheck haltedCheck, OrderResultCheck resultCheck, RobotEventLogService eventLogs,
			RobotPublisher publisher, BrokerConnection broker, ApplicationEventPublisher events, Clock clock,
			@Value("${a201.robot-id}") String robotId) {
		this.clientManager = clientManager;
		this.store = store;
		this.inbox = inbox;
		this.responseCheck = responseCheck;
		this.actionCheck = actionCheck;
		this.haltedCheck = haltedCheck;
		this.resultCheck = resultCheck;
		this.eventLogs = eventLogs;
		this.publisher = publisher;
		this.broker = broker;
		this.events = events;
		this.clock = clock;
		this.robotId = RobotTopics.requireRobotId(robotId);
	}

	/** 클라이언트 관리자가 접속하기(SmartLifecycle start) 전에 붙는다. 접속 직후 오는 쌓인 이벤트도 받는다 */
	@PostConstruct
	void register() {
		clientManager.<MqttMessage>addDefaultMessageHandler(this::onMessage);
		clientManager.addCallback(this::onConnected);
	}

	/** 접속·재접속 때마다 구독하고 ONLINE 을 알린다. 세션이 남아 있어도 다시 구독하면 retain 된 connection·state 를 다시 받는다 */
	void onConnected(boolean reconnect) {
		broker.connected(clock.instant());
		log.info("브로커에 {} ({})", reconnect ? "다시 붙었다" : "붙었다", clientManager.getUrl());
		MqttSubscription[] subscriptions = Arrays.stream(RobotTopics.SUBSCRIPTIONS)
			.map(topic -> new MqttSubscription(topic, QOS))
			.toArray(MqttSubscription[]::new);
		try {
			clientManager.getClient().subscribe(subscriptions, null, new MqttActionListener() {

				@Override
				public void onSuccess(IMqttToken token) {
					log.info("로봇 토픽을 구독했다: {}", Arrays.toString(RobotTopics.SUBSCRIPTIONS));
				}

				@Override
				public void onFailure(IMqttToken token, Throwable e) {
					log.error("로봇 토픽을 구독하지 못했다", e);
				}

			}, null);
		}
		catch (MqttException e) {
			log.error("로봇 토픽을 구독하지 못했다", e);
		}
		publisher.publishServerConnection(RobotPublisher.ONLINE);
	}

	/** MQTT 콜백. 예외를 밖으로 내지 않는다 */
	void onMessage(String topic, MqttMessage message) {
		try {
			handle(topic, message.getPayload(), message.isRetained());
		}
		catch (InvalidRobotMessageException e) {
			log.warn("로봇 메시지를 버렸다 ({}): {}", topic, e.getMessage());
		}
		catch (RuntimeException e) {
			log.error("로봇 메시지를 처리하지 못했다 ({})", topic, e);
		}
	}

	/** @param retained 서버가 구독할 때 브로커가 보낸 retain 값이다. 로봇이 지금 보낸 것이 아니다 */
	private void handle(String topic, byte[] payload, boolean retained) {
		Optional<Topic> parsed = RobotTopics.parse(topic);
		if (parsed.isEmpty()) {
			// 서버 자신의 mm/v1/server/connection
			return;
		}
		String robot = parsed.get().robotId();
		if (!robotId.equals(robot)) {
			// state 는 1Hz 로 오므로 로봇마다 처음 한 번만 경고한다
			if (unknownRobots.add(robot)) {
				log.warn("모르는 로봇 {} 의 메시지를 무시한다 ({}). 다음부터는 DEBUG 로 남긴다", robot, topic);
			}
			else {
				log.debug("모르는 로봇 {} 의 메시지를 무시했다 ({})", robot, topic);
			}
			return;
		}
		if (payload.length == 0) {
			// retain 을 지우는 빈 메시지
			return;
		}
		Instant now = clock.instant();
		Instant seenAt = retained ? null : now;
		switch (parsed.get().kind()) {
			case CONNECTION -> onConnection(robot, RobotMessages.read(payload, Connection.class), seenAt, now);
			case STATE -> onState(robot, RobotMessages.read(payload, RobotState.class), seenAt);
			case EVENT -> onEvent(robot, RobotEvent.parse(payload), now);
		}
	}

	private void onConnection(String robot, Connection connection, Instant seenAt, Instant now) {
		requireSameRobot(robot, connection.robotId());
		if (connection.connectionState() == null) {
			throw new InvalidRobotMessageException("connectionState 가 없다");
		}
		// retain 이라 다시 붙으면 같은 값을 또 받는다. 바뀐 것만 남긴다 (통신 규격 4.1)
		if (store.updateConnection(robot, connection.connectionState(), seenAt)) {
			log.info("로봇 {} 연결: {}", robot, connection.connectionState());
			events.publishEvent(new RobotLinkChanged(robot));
			eventLogs.recordConnection(robot, connection.connectionState(), connection.ts(), now);
		}
	}

	private void onState(String robot, RobotState state, Instant seenAt) {
		requireSameRobot(robot, state.robotId());
		boolean firstSinceOnline = store.get(robot).map(RobotSnapshot::stateStale).orElse(false);
		RobotState previous = store.updateState(robot, state, seenAt);
		// 관제 표시는 지시 확인보다 먼저 알린다. 받는 쪽은 예외를 밖으로 내지 않는다
		events.publishEvent(new RobotStateReceived(robot));
		responseCheck.onState(previous, state);
		actionCheck.onState(robot, previous, state);
		// 수락과 즉시 명령 결과를 반영한 뒤에 본다. resume 이 받아들여진 작업은 이미 RUNNING 이다
		boolean fresh = firstSinceOnline || seenAt == null;
		haltedCheck.onState(robot, previous, state, fresh);
		// 로봇이 지시를 끝냈다고 알리면 끝 보고(ORDER_FINISHED)를 기다리기 시작한 때로 남긴다 (통신 규격 6.4)
		resultCheck.onState(previous, state, fresh);
	}

	private void onEvent(String robot, RobotEvent event, Instant now) {
		requireSameRobot(robot, event.robotId());
		store.touch(robot, now);
		// 트랜잭션이 커밋된 뒤에 보낸다. 커밋 전에 보내면 DB 에 없는 지시를 로봇이 실행할 수 있다
		inbox.receive(robot, event, now).ifPresent(order -> publisher.publishOrder(robot, order));
	}

	private static void requireSameRobot(String topicRobot, String bodyRobot) {
		if (!topicRobot.equals(bodyRobot)) {
			throw new InvalidRobotMessageException("토픽의 로봇 " + topicRobot + " 과 본문의 robotId " + bodyRobot + " 가 다르다");
		}
	}

	@Override
	public void start() {
		running = true;
	}

	/** 정상 종료 전에 OFFLINE 을 알린다. 정상 종료면 브로커는 Last Will(CONNECTIONBROKEN)을 보내지 않는다 (통신 규격 4.6) */
	@Override
	public void stop() {
		running = false;
		IMqttToken token = publisher.publishServerConnection(RobotPublisher.OFFLINE);
		if (token == null) {
			return;
		}
		try {
			token.waitForCompletion(OFFLINE_WAIT_MILLIS);
		}
		catch (MqttException e) {
			log.warn("OFFLINE 을 보냈는지 확인하지 못했다: {}", e.getMessage());
		}
	}

	@Override
	public boolean isRunning() {
		return running;
	}

	@Override
	public int getPhase() {
		return PHASE;
	}

}
