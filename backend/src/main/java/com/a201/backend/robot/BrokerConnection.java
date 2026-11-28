package com.a201.backend.robot;

import java.time.Instant;
import java.util.Optional;

import org.eclipse.paho.mqttv5.client.IMqttAsyncClient;
import org.eclipse.paho.mqttv5.client.MqttConnectionOptions;
import org.springframework.integration.mqtt.core.ClientManager;
import org.springframework.stereotype.Component;

/**
 * 서버가 브로커에 붙어 있는지. 끊겼거나 다시 붙은 지 얼마 안 됐으면 로봇 state 가 낡았거나 아직 오지 않았을 수 있어,
 * 응답 없음과 대기 작업 시작을 판단하지 않는다 (통신 규격 6.4).
 * 끊김은 클라이언트에 직접 묻는다. {@link org.springframework.integration.mqtt.core.Mqttv5ClientManager} 는 끊겼을 때 알리지 않는다.
 */
@Component
class BrokerConnection {

	private final ClientManager<IMqttAsyncClient, MqttConnectionOptions> clientManager;

	private volatile Instant connectedAt;

	BrokerConnection(ClientManager<IMqttAsyncClient, MqttConnectionOptions> clientManager) {
		this.clientManager = clientManager;
	}

	/** 접속·재접속할 때 {@link RobotLink} 가 부른다 */
	void connected(Instant at) {
		connectedAt = at;
	}

	/** 지금 붙어 있으면 마지막으로 붙은 시각 */
	Optional<Instant> connectedSince() {
		return clientManager.isConnected() ? Optional.ofNullable(connectedAt) : Optional.empty();
	}

}
