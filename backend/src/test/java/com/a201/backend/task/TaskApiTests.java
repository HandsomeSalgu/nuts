package com.a201.backend.task;

import static org.assertj.core.api.Assertions.assertThat;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.util.UUID;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.context.annotation.Import;

import com.a201.backend.TestEquipment;
import com.a201.backend.TestLogin;
import com.a201.backend.TestcontainersConfiguration;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** 작업 생성·조회 API. 필드 이름은 snake_case, 시각은 KST 로 나간다. */
@Import(TestcontainersConfiguration.class)
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
class TaskApiTests {

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private HttpClient http;

	@Autowired
	JdbcTemplate jdbc;

	@Value("${local.server.port}")
	int port;

	@BeforeEach
	void login() throws Exception {
		http = TestLogin.loggedIn(port);
	}

	@Test
	void createdTaskCanBeReadBack() throws Exception {
		String equipment = equipment();
		long event = TestEquipment.anomalyEvent(jdbc, equipment);

		HttpResponse<String> created = post("{\"equipment_id\":\"" + equipment + "\",\"anomaly_event_id\":" + event + "}");

		assertThat(created.statusCode()).isEqualTo(201);
		JsonNode body = JSON.readTree(created.body());
		long id = body.get("id").asLong();
		assertThat(created.headers().firstValue("Location")).hasValue("/api/tasks/" + id);
		assertThat(body.get("status").asString()).isEqualTo("PENDING");
		assertThat(body.get("robot_id").asString()).isEqualTo("mm-01");
		assertThat(body.get("equipment_id").asString()).isEqualTo(equipment);
		assertThat(body.get("anomaly_event_id").asLong()).isEqualTo(event);
		assertThat(body.get("created_at").asString()).endsWith("+09:00");
		assertThat(body.get("steps")).extracting(step -> step.get("step").asString())
				.as("점검 지시의 단계만 둔다").containsExactly("NAVIGATE", "DOCK", "CHECK_BOLT");
		assertThat(body.get("orders")).as("시작 전").isEmpty();
		assertThat(body.get("order_result_overdue").asBoolean()).as("끝 보고 누락 표시 (API 4.2)").isFalse();

		HttpResponse<String> read = get("/api/tasks/" + id);

		assertThat(read.statusCode()).isEqualTo(200);
		JsonNode readBody = JSON.readTree(read.body());
		assertThat(readBody.get("id").asLong()).isEqualTo(id);
		assertThat(readBody.get("steps")).hasSize(3);
		assertThat(readBody.get("steps").get(0).get("status").asString()).isEqualTo("PENDING");
	}

	@Test
	void unregisteredEquipmentIsNotFound() throws Exception {
		String unregistered = "eq-" + UUID.randomUUID().toString().substring(0, 8);

		HttpResponse<String> response = post("{\"equipment_id\":\"" + unregistered + "\"}");

		assertThat(response.statusCode()).isEqualTo(404);
		assertThat(JSON.readTree(response.body()).get("code").asString()).isEqualTo("EQUIPMENT_NOT_FOUND");
	}

	@Test
	void secondTaskForSameEquipmentIsConflict() throws Exception {
		String request = "{\"equipment_id\":\"" + equipment() + "\"}";
		assertThat(post(request).statusCode()).isEqualTo(201);

		assertThat(post(request).statusCode()).isEqualTo(409);
	}

	@Test
	void equipmentIdIsNormalized() throws Exception {
		String equipment = equipment();

		HttpResponse<String> created = post("{\"equipment_id\":\" " + equipment.toUpperCase() + " \"}");

		assertThat(created.statusCode()).isEqualTo(201);
		assertThat(JSON.readTree(created.body()).get("equipment_id").asString()).isEqualTo(equipment);
		assertThat(post("{\"equipment_id\":\"" + equipment + "\"}").statusCode())
				.as("대소문자·공백만 다른 같은 설비").isEqualTo(409);
	}

	@Test
	void blankEquipmentIsBadRequest() throws Exception {
		assertThat(post("{\"equipment_id\":\" \"}").statusCode()).isEqualTo(400);
	}

	@Test
	void malformedEquipmentIsBadRequest() throws Exception {
		assertThat(post("{\"equipment_id\":\"eq/01\"}").statusCode()).isEqualTo(400);
	}

	@Test
	void unknownTaskIsNotFound() throws Exception {
		assertThat(get("/api/tasks/999999999").statusCode()).isEqualTo(404);
	}

	@Test
	void idleRobotIsNotBusy() throws Exception {
		// 이 테스트 클래스는 작업을 시작하지 않으므로 로봇은 작업 중이 아니다
		HttpResponse<String> response = get("/api/robots/mm-01/busy");

		assertThat(response.statusCode()).isEqualTo(200);
		JsonNode body = JSON.readTree(response.body());
		assertThat(body.get("robot_id").asString()).isEqualTo("mm-01");
		assertThat(body.get("busy").asBoolean()).isFalse();
		assertThat(body.get("task_id").isNull()).isTrue();
		assertThat(body.get("task_status").isNull()).isTrue();
	}

	@Test
	void unknownRobotIsNotFound() throws Exception {
		assertThat(get("/api/robots/mm-99/busy").statusCode()).isEqualTo(404);
	}

	private HttpResponse<String> post(String json) throws Exception {
		return http.send(HttpRequest.newBuilder(uri("/api/tasks"))
				.header(TestLogin.CSRF_HEADER, TestLogin.csrf(http))
				.header("Content-Type", "application/json")
				.POST(HttpRequest.BodyPublishers.ofString(json))
				.build(), HttpResponse.BodyHandlers.ofString());
	}

	private HttpResponse<String> get(String path) throws Exception {
		return http.send(HttpRequest.newBuilder(uri(path)).GET().build(), HttpResponse.BodyHandlers.ofString());
	}

	private URI uri(String path) {
		return URI.create("http://localhost:" + port + path);
	}

	private String equipment() {
		return TestEquipment.registerNew(jdbc);
	}

}
