package com.a201.backend.robot;

import java.nio.charset.StandardCharsets;
import java.time.Clock;

import org.eclipse.paho.mqttv5.client.MqttConnectionOptions;
import org.eclipse.paho.mqttv5.client.persist.MemoryPersistence;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Primary;
import org.springframework.integration.mqtt.core.Mqttv5ClientManager;
import org.springframework.util.StringUtils;

/**
 * 브로커 연결 (통신 규격 7장). 연결 유지와 재접속은 Spring Integration 의 {@link Mqttv5ClientManager} 가 한다.
 * 받는 쪽은 {@link RobotLink} 가 연결 전에 클라이언트 관리자에 직접 붙는다. Spring Integration 의 받는 어댑터는 연결된 뒤에
 * 붙어서, 세션을 이어 받을 때(Clean Start=false) 브로커가 바로 보내는 쌓인 이벤트를 놓칠 수 있기 때문이다.
 */
@Configuration(proxyBeanMethods = false)
@EnableConfigurationProperties(BrokerProperties.class)
class MqttConfig {

	/** 서버가 꺼져 있는 동안 온 QoS 1 이벤트를 브로커가 보관하는 시간 (통신 규격 7장) */
	static final long SESSION_EXPIRY_SECONDS = 3600;

	/** 서버가 비정상으로 끊기면 로봇이 7.5초(keep-alive 의 1.5배) 안에 Last Will 을 받는다 (통신 규격 4.1, 4.6) */
	static final int KEEP_ALIVE_SECONDS = 5;

	/** 끊기면 1초부터 두 배씩 늘려 다시 붙되 이 간격을 넘기지 않는다. Paho 기본(120초)이면 끊긴 동안 로봇 이벤트를 오래 못 받는다 */
	static final int RECONNECT_MAX_DELAY_SECONDS = 5;

	/** telemetry 연결의 클라이언트 ID 뒤에 붙인다. 같은 ID 로 두 곳이 붙으면 서로 끊는다 */
	static final String TELEMETRY_CLIENT_SUFFIX = "-telemetry";

	/** 로봇 connection·state·event 와 지시. 세션을 유지한다. 다른 곳은 이름 없이 이 연결을 받는다 */
	@Bean
	@Primary
	Mqttv5ClientManager robotMqttClientManager(BrokerProperties broker, Clock clock) {
		MqttConnectionOptions options = options(broker);
		options.setCleanStart(false);
		options.setSessionExpiryInterval(SESSION_EXPIRY_SECONDS);
		// 브로커에 맡겨 두는 메시지라 ts 는 접속할 때 값이다 (통신 규격 4.1 과 같다)
		options.setWill(RobotTopics.SERVER_CONNECTION,
				RobotPublisher.serverConnection(RobotPublisher.CONNECTION_BROKEN, clock.millis()));
		Mqttv5ClientManager manager = new Mqttv5ClientManager(options, broker.clientId());
		// 보내다 만 QoS 1 메시지를 파일로 남기지 않는다. 지시는 다시 보내지 않는 것이 규격이다 (통신 규격 6.1)
		manager.setPersistence(new MemoryPersistence());
		return manager;
	}

	/**
	 * 로봇 telemetry 만 받는 연결. 세션을 유지하지 않는다(Clean Start=true, 세션 만료 0).
	 * 위 연결로 구독하면 서버가 꺼진 동안 브로커가 10Hz telemetry 를 세션 대기열에 쌓는다(EMQX 기본 mqueue_store_qos0).
	 * 대기열(기본 1000건)이 차면 오래된 것부터 버려 같이 쌓인 로봇 event 를 잃는다. 지난 telemetry 는 화면에도 쓸모가 없다.
	 */
	@Bean
	Mqttv5ClientManager robotTelemetryClientManager(BrokerProperties broker) {
		MqttConnectionOptions options = options(broker);
		options.setCleanStart(true);
		options.setSessionExpiryInterval(0L);
		Mqttv5ClientManager manager = new Mqttv5ClientManager(options, broker.clientId() + TELEMETRY_CLIENT_SUFFIX);
		manager.setPersistence(new MemoryPersistence());
		return manager;
	}

	private static MqttConnectionOptions options(BrokerProperties broker) {
		MqttConnectionOptions options = new MqttConnectionOptions();
		options.setServerURIs(new String[] { broker.url() });
		options.setKeepAliveInterval(KEEP_ALIVE_SECONDS);
		options.setAutomaticReconnect(true);
		options.setAutomaticReconnectDelay(1, RECONNECT_MAX_DELAY_SECONDS);
		if (StringUtils.hasText(broker.username())) {
			options.setUserName(broker.username());
			options.setPassword(broker.password() == null ? new byte[0]
					: broker.password().getBytes(StandardCharsets.UTF_8));
		}
		return options;
	}

}
