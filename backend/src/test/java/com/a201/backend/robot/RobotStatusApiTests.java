package com.a201.backend.robot;

import static org.assertj.core.api.Assertions.assertThat;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.util.List;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Value;

import com.a201.backend.TestLogin;
import com.a201.backend.robot.FakeRobot.Received;
import com.a201.backend.task.Task;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** 로봇 현재 상태 API(API 8.1)와 서버 연결 알림(통신 규격 4.6). 테스트 케이스 21~25. */
class RobotStatusApiTests extends RobotMqttTestBase {

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private HttpClient http;

	@Value("${local.server.port}")
	int port;

	@BeforeEach
	void login() throws Exception {
		http = TestLogin.loggedIn(port);
	}

	@Test
	void neverConnectedRobotIsDisconnectedWithEmptyFields() throws Exception {
		JsonNode body = status(ROBOT);

		assertThat(body.get("robot_id").asString()).isEqualTo(ROBOT);
		assertThat(body.get("connected").asBoolean()).isFalse();
		for (String field : List.of("last_seen_at", "mode", "task_id", "order_id", "order_state", "step_seq", "step",
				"pose", "bit_id", "battery", "errors")) {
			assertThat(body.get(field).isNull()).as(field).isTrue();
		}
	}

	@Test
	void showsLatestStateWithTaskOfOrder() throws Exception {
		Task task = startTask(EQUIPMENT);
		String order = "ord-" + task.getId() + "-1";
		sendConnection("ONLINE");
		awaitState(robot.state(FakeRobot.fields("mode", "AUTO", "orderId", order, "orderState", "RUNNING",
				"rejectedOrder", null, "stepSeq", 2, "stepAction", "DOCK", "pose",
				FakeRobot.fields("x", 1.25, "y", -0.40, "theta", 1.571), "bitId", "HEX3", "battery",
				List.of(FakeRobot.fields("pack", "base", "percent", 76)), "errors",
				List.of(FakeRobot.fields("code", "ARM_TEMP", "level", "WARNING", "message", "팔 온도 높음")))));

		JsonNode body = status(ROBOT);

		assertThat(body.get("connected").asBoolean()).isTrue();
		assertThat(body.get("last_seen_at").asString()).endsWith("+09:00");
		assertThat(body.get("mode").asString()).isEqualTo("AUTO");
		assertThat(body.get("task_id").asLong()).isEqualTo(task.getId());
		assertThat(body.get("order_id").asString()).isEqualTo(order);
		assertThat(body.get("order_state").asString()).isEqualTo("RUNNING");
		assertThat(body.get("step_seq").asInt()).isEqualTo(2);
		assertThat(body.get("step").asString()).isEqualTo("DOCK");
		assertThat(body.get("pose").get("x").asDouble()).isEqualTo(1.25);
		assertThat(body.get("pose").get("theta").asDouble()).isEqualTo(1.571);
		assertThat(body.get("bit_id").asString()).isEqualTo("HEX3");
		assertThat(body.get("battery").get(0).get("pack").asString()).isEqualTo("base");
		assertThat(body.get("battery").get(0).get("percent").asInt()).isEqualTo(76);
		assertThat(body.get("errors").get(0).get("code").asString()).isEqualTo("ARM_TEMP");
		assertThat(body.get("errors").get(0).get("level").asString()).isEqualTo("WARNING");
	}

	@Test
	void brokenConnectionKeepsLastState() throws Exception {
		sendConnection("ONLINE");
		sendState("AUTO", null, null);

		sendConnection("CONNECTIONBROKEN");

		JsonNode body = status(ROBOT);
		assertThat(body.get("connected").asBoolean()).isFalse();
		assertThat(body.get("mode").asString()).isEqualTo("AUTO");
	}

	@Test
	void unknownRobotIsNotFound() throws Exception {
		HttpResponse<String> response = get("/api/robots/mm-99");

		assertThat(response.statusCode()).isEqualTo(404);
		assertThat(JSON.readTree(response.body()).get("code").asString()).isEqualTo("ROBOT_NOT_FOUND");
	}

	@Test
	void serverPublishesRetainedOnline() throws Exception {
		Received online = robot.nextServerConnection(WAIT);

		assertThat(online).as("구독하면 retain 된 값을 바로 받는다").isNotNull();
		assertThat(online.message().isRetained()).isTrue();
		assertThat(online.json().get("schemaVersion").asString()).isEqualTo("1.0");
		assertThat(online.json().get("connectionState").asString()).isEqualTo("ONLINE");
	}

	private JsonNode status(String robotId) throws Exception {
		HttpResponse<String> response = get("/api/robots/" + robotId);
		assertThat(response.statusCode()).isEqualTo(200);
		return JSON.readTree(response.body());
	}

	private HttpResponse<String> get(String path) throws Exception {
		return http.send(HttpRequest.newBuilder(URI.create("http://localhost:" + port + path)).GET().build(),
				HttpResponse.BodyHandlers.ofString());
	}

}
