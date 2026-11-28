package com.a201.backend.robot;

import static org.awaitility.Awaitility.await;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Duration;
import java.time.Instant;
import java.util.HexFormat;
import java.util.Objects;

import org.eclipse.paho.mqttv5.common.MqttException;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.context.annotation.Primary;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.containers.GenericContainer;

import com.a201.backend.TestEquipment;
import com.a201.backend.TestLogin;
import com.a201.backend.TestcontainersConfiguration;
import com.a201.backend.robot.RobotStateStore.RobotSnapshot;
import com.a201.backend.task.Task;
import com.a201.backend.task.TaskService;

/**
 * 로봇 MQTT 연동 통합 테스트의 공통 준비. 서버는 실제 EMQX 에 붙고, {@link FakeRobot} 이 로봇 노릇을 한다.
 * 시간은 {@link MutableClock} 으로 옮기고, 1초 확인은 꺼 두고 {@link RobotTicker#tick()} 을 직접 부른다.
 * 하위 클래스는 같은 컨텍스트(Postgres·EMQX)를 함께 쓰므로, 테스트마다 작업 기록과 로봇 기억을 비운다.
 */
@Import({ TestcontainersConfiguration.class, RobotMqttTestBase.ClockConfig.class })
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
abstract class RobotMqttTestBase {

	static final String ROBOT = FakeRobot.ROBOT_ID;

	/** 볼트가 3개인 설비 (테스트 설정 config/application.yml a201.bolts: b01 HEX3, b02 SKT7, b03 PH2) */
	static final String EQUIPMENT = "eq-lin-01";

	static final Duration WAIT = Duration.ofSeconds(5);

	/** {@link #EQUIPMENT} 의 설비 장치 키 원문 (API 9.2). 진동 요약을 올리는 테스트가 쓴다 */
	static final String EQUIPMENT_KEY = "test-device-key-" + EQUIPMENT;

	/** 하위 클래스가 컨텍스트 하나를 같이 쓰도록, 장치 키는 쓰는 테스트가 아니라 여기에 등록한다 */
	@DynamicPropertySource
	static void deviceKeys(DynamicPropertyRegistry registry) {
		registry.add("a201.device-keys.equipment-keys", () -> EQUIPMENT + ":" + sha256(EQUIPMENT_KEY));
	}

	private static String sha256(String value) {
		try {
			return HexFormat.of()
				.formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8)));
		}
		catch (NoSuchAlgorithmException e) {
			throw new IllegalStateException(e);
		}
	}

	@Autowired
	MutableClock clock;

	@Autowired
	TaskService taskService;

	@Autowired
	RobotStateStore store;

	@Autowired
	BrokerConnection broker;

	@Autowired
	RobotTicker ticker;

	@Autowired
	JdbcTemplate jdbc;

	@Autowired
	GenericContainer<?> emqxContainer;

	FakeRobot robot;

	@BeforeEach
	void startFromEmpty() throws MqttException {
		// ID 는 다시 1부터 쓰지 않는다. 앞 테스트의 늦게 처리된 state 가 같은 지시 ID 를 가리키지 않게 한다
		jdbc.execute("TRUNCATE task, received_robot_event, robot_event CASCADE");
		TestEquipment.register(jdbc, EQUIPMENT);
		store.clear();
		// 브로커에 붙은 지 오래된 것으로 둔다. 재접속 직후 보류는 따로 확인한다
		broker.connected(clock.instant().minus(Duration.ofMinutes(1)));
		robot = new FakeRobot(TestcontainersConfiguration.brokerUrl(emqxContainer));
	}

	@AfterEach
	void closeRobot() throws MqttException {
		robot.close();
	}

	/** 작업을 만들고 시작한다. 점검 지시 ord-{id}-1 이 SENT 다. 지시는 로봇에 보내지 않는다 */
	Task startTask(String equipmentId) {
		Task task = taskService.create(equipmentId, null);
		taskService.start(task.getId());
		return taskService.get(task.getId());
	}

	/** 조작한 운영자로 넘길 테스트 관리자 계정 id */
	long operator() {
		return TestLogin.adminId(jdbc);
	}

	Task task(long id) {
		return taskService.get(id);
	}

	/** state 를 보내고 서버가 받을 때까지 기다린다 */
	void sendState(String mode, String orderId, String orderState) {
		awaitState(robot.state(mode, orderId, orderState, null, null));
	}

	void awaitState(long ts) {
		await().atMost(WAIT)
			.until(() -> store.get(ROBOT).map(RobotSnapshot::state).map(RobotState::ts).filter(t -> t == ts).isPresent());
	}

	void sendConnection(String connectionState) {
		robot.connection(connectionState);
		await().atMost(WAIT)
			.until(() -> store.get(ROBOT)
				.map(RobotSnapshot::connectionState)
				.filter(connectionState::equals)
				.isPresent());
	}

	/** 이벤트를 보내고 서버가 받아 커밋할 때까지 기다린다 */
	String sendEvent(String type, String orderId, Object... fields) {
		String eventId = robot.event(type, orderId, fields);
		awaitReceived(eventId);
		return eventId;
	}

	void awaitReceived(String eventId) {
		await().atMost(WAIT)
			.until(() -> Objects.equals(1, jdbc.queryForObject(
					"SELECT count(*) FROM received_robot_event WHERE event_id = ?", Integer.class, eventId)));
	}

	int receivedEvents() {
		return jdbc.queryForObject("SELECT count(*) FROM received_robot_event", Integer.class);
	}

	int heldFinishes() {
		return jdbc.queryForObject("SELECT count(*) FROM received_robot_event WHERE held_payload IS NOT NULL",
				Integer.class);
	}

	/** 로봇 시각(epoch ms)으로 보낼 지금 */
	long nowMillis() {
		return clock.millis();
	}

	@TestConfiguration(proxyBeanMethods = false)
	static class ClockConfig {

		static final Instant START = Instant.parse("2026-10-30T01:00:00Z");

		@Bean
		@Primary
		MutableClock testClock() {
			return new MutableClock(START);
		}

	}

}
