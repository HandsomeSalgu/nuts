package com.a201.backend.robot;

import java.time.Clock;
import java.util.Map;

import org.eclipse.paho.mqttv5.client.IMqttAsyncClient;
import org.eclipse.paho.mqttv5.client.IMqttToken;
import org.eclipse.paho.mqttv5.client.MqttConnectionOptions;
import org.eclipse.paho.mqttv5.common.MqttException;
import org.eclipse.paho.mqttv5.common.MqttMessage;
import org.eclipse.paho.mqttv5.common.packet.MqttProperties;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.integration.mqtt.core.ClientManager;
import org.springframework.stereotype.Component;

import com.a201.backend.robot.RobotMessages.InstantActions;
import com.a201.backend.robot.RobotMessages.Order;
import com.a201.backend.robot.RobotMessages.ServerConnection;
import com.a201.backend.robot.RobotMessages.Teleop;
import com.a201.backend.robot.RobotMessages.TeleopLocate;
import com.a201.backend.task.RobotOrder;

/**
 * 서버 → 로봇 발행 (통신 규격 3장). 보내기만 하고 기다리지 않는다. 받았는지는 로봇 state 로 확인한다 (통신 규격 6.1).
 * 보내지 못하면 로그만 남긴다. 지시는 SENT 로 남아 응답 없음으로 멈추고, 다시 보내지 않는다.
 */
@Component
class RobotPublisher {

	static final String ONLINE = "ONLINE";

	static final String OFFLINE = "OFFLINE";

	static final String CONNECTION_BROKEN = "CONNECTIONBROKEN";

	/** 끊겼다 다시 붙은 로봇이 서버가 이미 응답 없음으로 정리한 지시를 늦게 받아 실행하지 않게 한다 (통신 규격 6.1) */
	static final long ORDER_EXPIRY_SECONDS = 3;

	private static final int QOS = 1;

	/** 원격 조작 명령·터치 위치 요청은 QoS 0 이다. 늦은 명령은 다시 받기보다 버리는 편이 안전하다 (원격 조작 규격 2장) */
	private static final int TELEOP_QOS = 0;

	/** 원격 조작 명령의 만료. MQTT 5 만료의 최소 단위다. 실제 거르기는 로봇의 T_stale·T_hold 가 한다 (원격 조작 규격 6장) */
	static final long TELEOP_EXPIRY_SECONDS = 1;

	/** 터치 위치 요청의 만료. 서버는 2초까지 답을 기다린다 (원격 조작 규격 4.6) */
	static final long LOCATE_EXPIRY_SECONDS = 2;

	private static final Logger log = LoggerFactory.getLogger(RobotPublisher.class);

	private final ClientManager<IMqttAsyncClient, MqttConnectionOptions> clientManager;

	private final Clock clock;

	RobotPublisher(ClientManager<IMqttAsyncClient, MqttConnectionOptions> clientManager, Clock clock) {
		this.clientManager = clientManager;
		this.clock = clock;
	}

	/** 지시 (통신 규격 4.4). QoS 1, retain 하지 않는다 */
	void publishOrder(String robotId, RobotOrder order) {
		if (publish(RobotTopics.order(robotId), orderMessage(robotId, order, clock.millis()),
				"지시 " + order.orderId()) != null) {
			log.info("로봇 {} 에 지시 {} ({}) 를 보냈다", robotId, order.orderId(), order.orderType());
		}
	}

	/**
	 * 즉시 명령 (통신 규격 4.5). 지시처럼 QoS 1, retain 하지 않고 만료 3초를 건다 (통신 규격 6.1).
	 * 받았는지는 state 의 actionStates 로 확인한다 ({@link InstantActionCheck}).
	 */
	void publishInstantAction(String robotId, String actionId, String actionType) {
		MqttMessage message = instantActionMessage(robotId, actionId, actionType, clock.millis());
		if (publish(RobotTopics.instantActions(robotId), message, "즉시 명령 " + actionId) != null) {
			log.info("로봇 {} 에 즉시 명령 {} ({}) 를 보냈다", robotId, actionId, actionType);
		}
	}

	/**
	 * params 를 담은 즉시 명령 (원격 조작 규격 4.1: teleopStart·teleopEnd). QoS 1, 만료 3초.
	 * 받았는지는 state 의 actionStates 로 확인한다 ({@link TeleopSessions}).
	 *
	 * @return 브로커에 넘겼으면 true
	 */
	boolean publishInstantAction(String robotId, String actionId, String actionType, Map<String, Object> params) {
		MqttProperties properties = new MqttProperties();
		properties.setMessageExpiryInterval(ORDER_EXPIRY_SECONDS);
		byte[] payload = RobotMessages.write(InstantActions.of(robotId, actionId, actionType, params, clock.millis()));
		if (publish(RobotTopics.instantActions(robotId), new MqttMessage(payload, QOS, false, properties),
				"즉시 명령 " + actionId) == null) {
			return false;
		}
		log.info("로봇 {} 에 즉시 명령 {} ({}) 를 보냈다", robotId, actionId, actionType);
		return true;
	}

	/** 원격 조작 명령 (원격 조작 규격 4.2). QoS 0, retain 하지 않고 만료 1초. 20Hz 라 로그를 남기지 않는다 */
	boolean publishTeleop(String robotId, Teleop teleop) {
		return publish(RobotTopics.teleop(robotId), teleopMessage(teleop), "원격 조작 명령 " + teleop.seq()) != null;
	}

	/** 손목 영상 화소 → 점 요청 (원격 조작 규격 4.6). QoS 0, 만료 2초 */
	boolean publishTeleopLocate(String robotId, TeleopLocate locate) {
		MqttProperties properties = new MqttProperties();
		properties.setMessageExpiryInterval(LOCATE_EXPIRY_SECONDS);
		return publish(RobotTopics.teleopLocate(robotId),
				new MqttMessage(RobotMessages.write(locate), TELEOP_QOS, false, properties),
				"터치 위치 요청 " + locate.requestId()) != null;
	}

	static MqttMessage teleopMessage(Teleop teleop) {
		MqttProperties properties = new MqttProperties();
		properties.setMessageExpiryInterval(TELEOP_EXPIRY_SECONDS);
		return new MqttMessage(RobotMessages.write(teleop), TELEOP_QOS, false, properties);
	}

	/** 서버 연결 알림 (통신 규격 4.6). retain 이라 나중에 붙은 로봇도 받는다 */
	IMqttToken publishServerConnection(String connectionState) {
		return publish(RobotTopics.SERVER_CONNECTION, serverConnection(connectionState, clock.millis()),
				"서버 연결 " + connectionState);
	}

	static MqttMessage orderMessage(String robotId, RobotOrder order, long ts) {
		MqttProperties properties = new MqttProperties();
		properties.setMessageExpiryInterval(ORDER_EXPIRY_SECONDS);
		return new MqttMessage(RobotMessages.write(Order.of(robotId, order, ts)), QOS, false, properties);
	}

	static MqttMessage instantActionMessage(String robotId, String actionId, String actionType, long ts) {
		MqttProperties properties = new MqttProperties();
		properties.setMessageExpiryInterval(ORDER_EXPIRY_SECONDS);
		byte[] payload = RobotMessages.write(InstantActions.of(robotId, actionId, actionType, ts));
		return new MqttMessage(payload, QOS, false, properties);
	}

	static MqttMessage serverConnection(String connectionState, long ts) {
		byte[] payload = RobotMessages.write(new ServerConnection(RobotMessages.SCHEMA_VERSION, ts, connectionState));
		return new MqttMessage(payload, QOS, true, new MqttProperties());
	}

	private IMqttToken publish(String topic, MqttMessage message, String what) {
		IMqttAsyncClient client = clientManager.getClient();
		if (client == null || !client.isConnected()) {
			log.error("브로커에 붙어 있지 않아 {} 를 보내지 못했다 ({})", what, topic);
			return null;
		}
		try {
			return client.publish(topic, message);
		}
		catch (MqttException e) {
			log.error("{} 를 보내지 못했다 ({}): {}", what, topic, e.getMessage());
			return null;
		}
	}

}
