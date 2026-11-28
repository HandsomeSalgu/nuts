package com.a201.backend;

import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.context.annotation.Bean;
import org.springframework.test.context.DynamicPropertyRegistrar;
import org.testcontainers.containers.GenericContainer;
import org.testcontainers.containers.wait.strategy.Wait;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

@TestConfiguration(proxyBeanMethods = false)
public class TestcontainersConfiguration {

	public static final int MQTT_PORT = 1883;

	@Bean
	@ServiceConnection
	PostgreSQLContainer postgresContainer() {
		// compose.yaml 과 같은 버전을 쓴다
		return new PostgreSQLContainer(DockerImageName.parse("postgres:17-alpine"));
	}

	/** 로봇–서버 MQTT 브로커. compose.yaml 과 같은 버전을 쓴다. 서버는 뜰 때 붙으므로 모든 테스트 컨텍스트에 둔다 */
	@Bean
	GenericContainer<?> emqxContainer() {
		return new GenericContainer<>(DockerImageName.parse("emqx/emqx:5.8.9")).withExposedPorts(MQTT_PORT)
			.waitingFor(Wait.forLogMessage(".*is running now.*\\n", 1));
	}

	@Bean
	DynamicPropertyRegistrar mqttUrl(GenericContainer<?> emqxContainer) {
		return registry -> registry.add("a201.mqtt.url", () -> brokerUrl(emqxContainer));
	}

	public static String brokerUrl(GenericContainer<?> emqx) {
		return "tcp://" + emqx.getHost() + ":" + emqx.getMappedPort(MQTT_PORT);
	}

}
