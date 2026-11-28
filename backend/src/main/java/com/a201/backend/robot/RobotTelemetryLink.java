package com.a201.backend.robot;

import java.time.Clock;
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
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.integration.mqtt.core.ClientManager;
import org.springframework.stereotype.Component;

import com.a201.backend.robot.RobotTopics.TelemetryTopic;

import jakarta.annotation.PostConstruct;
import tools.jackson.databind.JsonNode;

/**
 * 로봇 telemetry 를 받아 관제 실시간 전송과 원격 조작(telemetry/teleop/*)에 넘긴다.
 * 저장하지 않는다 (통신 규격 3장).
 * <ul>
 * <li>세션을 유지하지 않는 연결({@link MqttConfig#robotTelemetryClientManager})로 받는다. 서버가 꺼진 동안의 telemetry 는 버린다.</li>
 * <li>telemetry 도 로봇 메시지라 마지막 수신 시각을 바꾼다 (API 8.1 last_seen_at).</li>
 * <li>로봇 등록 전까지는 설정(a201.robot-id)의 로봇만 받는다. 다른 로봇은 {@link RobotLink} 가 경고한다.</li>
 * </ul>
 */
@Component
class RobotTelemetryLink {

	/** 로봇이 QoS 0 으로 보낸다 (통신 규격 3장) */
	private static final int QOS = 0;

	private static final Logger log = LoggerFactory.getLogger(RobotTelemetryLink.class);

	private final ClientManager<IMqttAsyncClient, MqttConnectionOptions> clientManager;

	private final RobotStateStore store;

	private final ApplicationEventPublisher events;

	private final Clock clock;

	private final String robotId;

	/** 10Hz 로 오므로 토픽마다 처음 한 번만 경고한다 */
	private final Set<String> warnedKinds = ConcurrentHashMap.newKeySet();

	private volatile boolean subscribed;

	RobotTelemetryLink(
			@Qualifier("robotTelemetryClientManager") ClientManager<IMqttAsyncClient, MqttConnectionOptions> clientManager,
			RobotStateStore store, ApplicationEventPublisher events, Clock clock,
			@Value("${a201.robot-id}") String robotId) {
		this.clientManager = clientManager;
		this.store = store;
		this.events = events;
		this.clock = clock;
		this.robotId = robotId;
	}

	/** 클라이언트 관리자가 접속하기(SmartLifecycle start) 전에 붙는다 */
	@PostConstruct
	void register() {
		clientManager.<MqttMessage>addDefaultMessageHandler(this::onMessage);
		clientManager.addCallback(this::onConnected);
	}

	/** 세션을 유지하지 않으므로 접속·재접속 때마다 구독한다 */
	void onConnected(boolean reconnect) {
		subscribed = false;
		try {
			clientManager.getClient()
				.subscribe(new MqttSubscription[] { new MqttSubscription(RobotTopics.TELEMETRY_SUBSCRIPTION, QOS) }, null,
						new MqttActionListener() {

							@Override
							public void onSuccess(IMqttToken token) {
								subscribed = true;
								log.info("로봇 telemetry 를 구독했다: {}", RobotTopics.TELEMETRY_SUBSCRIPTION);
							}

							@Override
							public void onFailure(IMqttToken token, Throwable e) {
								log.error("로봇 telemetry 를 구독하지 못했다", e);
							}

						}, null);
		}
		catch (MqttException e) {
			log.error("로봇 telemetry 를 구독하지 못했다", e);
		}
	}

	/** 구독이 끝났는지. QoS 0 이라 구독 전에 로봇이 보낸 것은 받지 못한다 (테스트가 기다릴 때 쓴다) */
	boolean isSubscribed() {
		return subscribed && clientManager.isConnected();
	}

	/** MQTT 콜백. 예외를 밖으로 내지 않는다 (밖으로 나가면 Paho 가 연결을 끊는다) */
	void onMessage(String topic, MqttMessage message) {
		try {
			handle(topic, message.getPayload());
		}
		catch (InvalidRobotMessageException e) {
			if (warnedKinds.add(topic)) {
				log.warn("로봇 telemetry 를 버렸다 ({}): {}. 다음부터는 DEBUG 로 남긴다", topic, e.getMessage());
			}
			else {
				log.debug("로봇 telemetry 를 버렸다 ({}): {}", topic, e.getMessage());
			}
		}
		catch (RuntimeException e) {
			log.error("로봇 telemetry 를 처리하지 못했다 ({})", topic, e);
		}
	}

	private void handle(String topic, byte[] payload) {
		Optional<TelemetryTopic> parsed = RobotTopics.parseTelemetry(topic);
		// 원격 조작의 터치 위치 답·공구 축 (원격 조작 규격 4.6, 4.7). 관제 화면(robot.telemetry)에는 보내지 않는다
		boolean teleop = parsed.isEmpty();
		if (teleop) {
			parsed = RobotTopics.parseTeleopTelemetry(topic);
		}
		if (parsed.isEmpty() || !robotId.equals(parsed.get().robotId()) || payload.length == 0) {
			// 관제에 보내지 않는 종류이거나 모르는 로봇, retain 을 지우는 빈 메시지
			return;
		}
		JsonNode data = RobotMessages.readObject(payload);
		// 필드는 HW 가 정하므로 robotId 가 없어도 받는다. 있는데 토픽과 다르면 버린다
		JsonNode bodyRobot = data.get("robotId");
		if (bodyRobot != null && !bodyRobot.isNull() && !robotId.equals(bodyRobot.asString())) {
			throw new InvalidRobotMessageException("토픽의 로봇 " + robotId + " 과 본문의 robotId " + bodyRobot + " 가 다르다");
		}
		// 버리는 메시지는 이 로봇이 보냈다고 볼 수 없으므로 받은 것만 수신 시각에 넣는다
		store.touch(robotId, clock.instant());
		events.publishEvent(teleop ? new RobotTeleopTelemetryReceived(robotId, parsed.get().kind(), data)
				: new RobotTelemetryReceived(robotId, parsed.get().kind(), data));
	}

}
