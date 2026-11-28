package com.a201.backend.web;

import static org.assertj.core.api.Assertions.assertThat;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;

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

/** 모든 오류가 Problem Details 와 code 로 나가는지 실제 HTTP 로 확인한다. */
@Import(TestcontainersConfiguration.class)
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
class ApiErrorTests {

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
	void blankFieldIsInvalidRequestNamingTheField() throws Exception {
		JsonNode body = assertProblem(post("/api/tasks", "{\"equipment_id\":\" \"}"), 400, "INVALID_REQUEST");

		assertThat(body.get("detail").asString()).contains("equipment_id");
	}

	@Test
	void malformedJsonIsInvalidRequest() throws Exception {
		JsonNode body = assertProblem(post("/api/tasks", "{bad json"), 400, "INVALID_REQUEST");

		assertThat(body.get("detail").asString()).contains("JSON");
	}

	@Test
	void nonNumericPathValueIsInvalidRequest() throws Exception {
		JsonNode body = assertProblem(get("/api/tasks/abc"), 400, "INVALID_REQUEST");

		assertThat(body.get("detail").asString()).contains("task_id").contains("abc");
	}

	@Test
	void malformedEquipmentIdHasItsOwnCode() throws Exception {
		assertProblem(post("/api/tasks", "{\"equipment_id\":\"eq/01\"}"), 400, "INVALID_EQUIPMENT_ID");
	}

	@Test
	void missingTaskAndRobotHaveTheirOwnCodes() throws Exception {
		assertProblem(get("/api/tasks/999999999"), 404, "TASK_NOT_FOUND");
		assertProblem(get("/api/robots/amr-99/busy"), 404, "ROBOT_NOT_FOUND");
	}

	@Test
	void unknownPathIsNotFound() throws Exception {
		assertProblem(get("/api/no-such-path"), 404, "NOT_FOUND");
	}

	@Test
	void conflictsCarryTheirReason() throws Exception {
		String equipment = TestEquipment.registerNew(jdbc);
		assertThat(post("/api/tasks", "{\"equipment_id\":\"" + equipment + "\"}").statusCode()).isEqualTo(201);
		assertProblem(post("/api/tasks", "{\"equipment_id\":\"" + equipment + "\"}"), 409, "EQUIPMENT_BUSY");

		long event = TestEquipment.anomalyEvent(jdbc, TestEquipment.registerNew(jdbc));
		String first = "{\"equipment_id\":\"" + TestEquipment.registerNew(jdbc)
				+ "\",\"anomaly_event_id\":" + event + "}";
		String second = "{\"equipment_id\":\"" + TestEquipment.registerNew(jdbc)
				+ "\",\"anomaly_event_id\":" + event + "}";
		assertThat(post("/api/tasks", first).statusCode()).isEqualTo(201);
		assertProblem(post("/api/tasks", second), 409, "ANOMALY_EVENT_USED");
	}

	@Test
	void wrongMethodIsMethodNotAllowed() throws Exception {
		HttpResponse<String> response = http.send(HttpRequest.newBuilder(uri("/api/tasks"))
				.header(TestLogin.CSRF_HEADER, TestLogin.csrf(http))
				.DELETE()
				.build(),
				HttpResponse.BodyHandlers.ofString());

		assertProblem(response, 405, "METHOD_NOT_ALLOWED");
	}

	@Test
	void wrongContentTypeIsUnsupportedMediaType() throws Exception {
		HttpResponse<String> response = http.send(HttpRequest.newBuilder(uri("/api/tasks"))
				.header(TestLogin.CSRF_HEADER, TestLogin.csrf(http))
				.header("Content-Type", "text/plain")
				.POST(HttpRequest.BodyPublishers.ofString("eq-01"))
				.build(), HttpResponse.BodyHandlers.ofString());

		assertProblem(response, 415, "UNSUPPORTED_MEDIA_TYPE");
	}

	private JsonNode assertProblem(HttpResponse<String> response, int status, String code) throws Exception {
		assertThat(response.statusCode()).isEqualTo(status);
		assertThat(response.headers().firstValue("Content-Type")).get().asString()
				.startsWith("application/problem+json");
		JsonNode body = JSON.readTree(response.body());
		assertThat(body.get("status").asInt()).isEqualTo(status);
		assertThat(body.get("code").asString()).isEqualTo(code);
		assertThat(body.get("detail").asString()).isNotBlank();
		assertThat(body.get("instance").asString()).isEqualTo(response.uri().getPath());
		assertThat(body.has("timestamp")).as("Spring 기본 오류 형식이 아니다").isFalse();
		return body;
	}

	private HttpResponse<String> post(String path, String json) throws Exception {
		return http.send(HttpRequest.newBuilder(uri(path))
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

}
