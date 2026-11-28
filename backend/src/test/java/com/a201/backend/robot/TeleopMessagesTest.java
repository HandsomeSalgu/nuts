package com.a201.backend.robot;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.HashMap;
import java.util.Map;

import org.eclipse.paho.mqttv5.common.MqttMessage;
import org.junit.jupiter.api.Test;

import com.a201.backend.robot.RobotMessages.InstantActions;
import com.a201.backend.robot.RobotMessages.Teleop;
import com.a201.backend.robot.TeleopSessions.Normalized;

import tools.jackson.databind.JsonNode;

/** 원격 조작 메시지 형식과 화면 명령 확인 (원격 조작 규격 4.1·4.2·4.6, API 10.4). ROS·브로커 없이 */
class TeleopMessagesTest {

	private static TeleopCommand command(String space, Map<String, Double> joint, Map<String, Double> tcp,
			Map<String, Double> point, Double speed, Integer spindle) {
		return new TeleopCommand("tp-1", space, joint, tcp, point, speed, spindle);
	}

	@Test
	void jointCommandFillsMissingJointsWithZeroAndDropsOtherFields() {
		Normalized normalized = TeleopSessions
			.normalize(command("JOINT", Map.of("shoulder_pan", 0.5), Map.of("x", 1.0), Map.of("x", 0.1), 0.3, null))
			.orElseThrow();

		assertThat(normalized.space()).isEqualTo("JOINT");
		assertThat(normalized.joint()).containsExactly(Map.entry("shoulder_pan", 0.5), Map.entry("shoulder_lift", 0.0),
				Map.entry("elbow_flex", 0.0), Map.entry("wrist_flex", 0.0));
		assertThat(normalized.tcp()).isNull();
		assertThat(normalized.point()).isNull();
		assertThat(normalized.speed()).isNull();
		assertThat(normalized.spindle()).isZero();
	}

	@Test
	void jointCommandWithoutJointsIsTheStopMessage() {
		Normalized stop = TeleopSessions.normalize(command("JOINT", null, null, null, null, 0)).orElseThrow();

		assertThat(stop.joint().values()).containsOnly(0.0);
	}

	@Test
	void ratiosOutsideMinusOneToOneOrUnknownNamesAreRejected() {
		assertThat(TeleopSessions.normalize(command("JOINT", Map.of("shoulder_pan", 1.01), null, null, null, 0)))
			.isEmpty();
		assertThat(TeleopSessions.normalize(command("JOINT", Map.of("wrist_roll", 0.5), null, null, null, 0))).isEmpty();
		assertThat(TeleopSessions.normalize(command("JOINT", Map.of("elbow_flex", Double.NaN), null, null, null, 0)))
			.isEmpty();
		assertThat(TeleopSessions.normalize(command("TCP", null, Map.of("roll", 0.5), null, null, 0))).isEmpty();
		assertThat(TeleopSessions.normalize(command("TCP", null, Map.of("x", -1.5), null, null, 0))).isEmpty();
		Map<String, Double> withNull = new HashMap<>();
		withNull.put("shoulder_pan", null);
		assertThat(TeleopSessions.normalize(command("JOINT", withNull, null, null, null, 0))).isEmpty();
	}

	@Test
	void tcpCommandKeepsAxesInOrder() {
		Normalized tcp = TeleopSessions.normalize(command("TCP", null, Map.of("pitch", -0.2, "x", 1.0), null, null, 1))
			.orElseThrow();

		assertThat(tcp.tcp()).containsExactly(Map.entry("x", 1.0), Map.entry("y", 0.0), Map.entry("z", 0.0),
				Map.entry("pitch", -0.2));
		assertThat(tcp.joint()).isNull();
		assertThat(tcp.spindle()).isEqualTo(1);
	}

	@Test
	void pointCommandNeedsAllAxesAndSpeed() {
		Map<String, Double> point = Map.of("x", 0.182, "y", 0.021, "z", 0.004);

		Normalized normalized = TeleopSessions.normalize(command("POINT", null, null, point, 0.3, null)).orElseThrow();
		assertThat(normalized.point()).containsExactly(Map.entry("x", 0.182), Map.entry("y", 0.021),
				Map.entry("z", 0.004));
		assertThat(normalized.speed()).isEqualTo(0.3);

		assertThat(TeleopSessions.normalize(command("POINT", null, null, point, null, 0))).as("speed 없음").isEmpty();
		assertThat(TeleopSessions.normalize(command("POINT", null, null, point, 1.5, 0))).as("speed > 1").isEmpty();
		assertThat(TeleopSessions.normalize(command("POINT", null, null, Map.of("x", 0.1, "y", 0.1), 0.3, 0)))
			.as("z 없음")
			.isEmpty();
		assertThat(TeleopSessions.normalize(command("POINT", null, null, Map.of("x", 2.0, "y", 0.0, "z", 0.0), 0.3, 0)))
			.as("1 m 넘음")
			.isEmpty();
	}

	@Test
	void unknownSpaceOrSpindleIsRejected() {
		assertThat(TeleopSessions.normalize(command("BASE", null, null, null, null, 0))).isEmpty();
		assertThat(TeleopSessions.normalize(command(null, null, null, null, null, 0))).isEmpty();
		assertThat(TeleopSessions.normalize(command("JOINT", null, null, null, null, 2))).isEmpty();
		assertThat(TeleopSessions.normalize(command("joint", null, null, null, null, 0))).as("대소문자 그대로").isEmpty();
	}

	@Test
	void teleopMessageCarriesOnlyTheFieldsOfItsSpaceWithExpiryAndQosZero() {
		Teleop teleop = new Teleop(RobotMessages.SCHEMA_VERSION, 1_792_022_600_050L, "mm-01", "tp-5", 1234, "TCP",
				null, Map.of("x", 1.0, "y", 0.0, "z", 0.0, "pitch", 0.0), null, null, 0);

		MqttMessage message = RobotPublisher.teleopMessage(teleop);
		JsonNode json = RobotMessages.JSON.readTree(message.getPayload());

		assertThat(message.getQos()).isZero();
		assertThat(message.isRetained()).isFalse();
		assertThat(message.getProperties().getMessageExpiryInterval()).isEqualTo(RobotPublisher.TELEOP_EXPIRY_SECONDS);
		assertThat(json.get("schemaVersion").asString()).isEqualTo("1.0");
		assertThat(json.get("sessionId").asString()).isEqualTo("tp-5");
		assertThat(json.get("seq").asLong()).isEqualTo(1234);
		assertThat(json.get("space").asString()).isEqualTo("TCP");
		assertThat(json.get("tcp").get("x").asDouble()).isEqualTo(1.0);
		assertThat(json.get("spindle").asInt()).isZero();
		assertThat(json.has("joint")).isFalse();
		assertThat(json.has("point")).isFalse();
		assertThat(json.has("speed")).isFalse();
	}

	@Test
	void instantActionParamsOnlyForTeleopAndBumpSchemaVersion() {
		JsonNode pause = RobotMessages.JSON
			.readTree(RobotMessages.write(InstantActions.of("mm-01", "ia-1", "pause", 1L)));
		JsonNode start = RobotMessages.JSON.readTree(RobotMessages
			.write(InstantActions.of("mm-01", "tp-1", "teleopStart", Map.of("sessionId", "tp-5"), 1L)));

		assertThat(pause.get("schemaVersion").asString()).isEqualTo("1.0");
		assertThat(pause.get("actions").get(0).has("params")).as("기존 즉시 명령은 그대로").isFalse();
		assertThat(start.get("schemaVersion").asString()).isEqualTo("1.1");
		assertThat(start.get("actions").get(0).get("actionType").asString()).isEqualTo("teleopStart");
		assertThat(start.get("actions").get(0).get("params").get("sessionId").asString()).isEqualTo("tp-5");
	}

	@Test
	void teleopTopicsFollowTheSpec() {
		assertThat(RobotTopics.teleop("mm-01")).isEqualTo("mm/v1/mm-01/teleop");
		assertThat(RobotTopics.teleopLocate("mm-01")).isEqualTo("mm/v1/mm-01/teleop/locate");

		assertThat(RobotTopics.parseTeleopTelemetry("mm/v1/mm-01/telemetry/teleop/aim"))
			.hasValue(new RobotTopics.TelemetryTopic("mm-01", "aim"));
		assertThat(RobotTopics.parseTeleopTelemetry("mm/v1/mm-01/telemetry/teleop/locate"))
			.hasValue(new RobotTopics.TelemetryTopic("mm-01", "locate"));
		assertThat(RobotTopics.parseTeleopTelemetry("mm/v1/mm-01/telemetry/teleop/other")).isEmpty();
		assertThat(RobotTopics.parseTeleopTelemetry("mm/v1/mm-01/telemetry/joints")).isEmpty();
		assertThat(RobotTopics.parseTeleopTelemetry("mm/v1/server/telemetry/teleop/aim")).isEmpty();
		assertThat(RobotTopics.parseTelemetry("mm/v1/mm-01/telemetry/teleop/aim"))
			.as("관제 화면 robot.telemetry 로는 보내지 않는다")
			.isEmpty();
	}

}
