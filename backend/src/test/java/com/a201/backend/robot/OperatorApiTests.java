package com.a201.backend.robot;

import static com.a201.backend.robot.FakeRobot.action;
import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Value;

import com.a201.backend.TestLogin;
import com.a201.backend.task.OrderStatus;
import com.a201.backend.task.Task;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 중단·재개·종료 API (4.5~4.7)와 타임라인의 운영자 조작(4.4), 관제 operator_action.updated (10.2). #98.
 * 로봇 연결·정지 기록 API(8.3)는 RobotEventLogTests 가 본다.
 * 필드 이름은 snake_case, 시각은 KST 다.
 */
class OperatorApiTests extends RobotMqttTestBase {

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private HttpClient http;

	private final List<ControlClient> clients = new ArrayList<>();

	@Value("${local.server.port}")
	int port;

	@BeforeEach
	void login() throws Exception {
		http = TestLogin.loggedIn(port);
	}

	@AfterEach
	void closeClients() {
		clients.forEach(ControlClient::close);
	}

	@Test
	void stopReturnsAcceptedRequest() throws Exception {
		Task task = runningTask();

		HttpResponse<String> response = post("/api/tasks/" + task.getId() + "/stop");

		assertThat(response.statusCode()).isEqualTo(202);
		JsonNode body = JSON.readTree(response.body());
		assertThat(body.get("operator_action_id").asLong()).isPositive();
		assertThat(body.get("task_id").asLong()).isEqualTo(task.getId());
		assertThat(body.get("action").asString()).isEqualTo("STOP");
		assertThat(body.get("result").asString()).isEqualTo("PENDING");
		assertThat(body.get("requested_at").asString()).endsWith("+09:00");
		assertThat(body.get("task_status").asString()).isEqualTo("HALTED");
	}

	@Test
	void operatorRequestsOnWrongTaskStateAreConflicts() throws Exception {
		Task pending = taskService.create(EQUIPMENT, null);

		assertError(post("/api/tasks/" + pending.getId() + "/stop"), 409, "INVALID_TRANSITION");
		assertError(post("/api/tasks/" + pending.getId() + "/resume"), 409, "INVALID_TRANSITION");
		assertError(post("/api/tasks/999999/stop"), 404, "TASK_NOT_FOUND");
	}

	@Test
	void resumeConflictsAreReportedWithCodes() throws Exception {
		Task task = runningTask();
		post("/api/tasks/" + task.getId() + "/stop");

		HttpResponse<String> first = post("/api/tasks/" + task.getId() + "/resume");

		assertThat(first.statusCode()).isEqualTo(202);
		assertThat(JSON.readTree(first.body()).get("task_status").asString()).as("로봇이 받아들이기 전")
			.isEqualTo("HALTED");
		assertError(post("/api/tasks/" + task.getId() + "/resume"), 409, "RESUME_PENDING");

		sendConnection("CONNECTIONBROKEN");
		assertError(post("/api/tasks/" + task.getId() + "/resume"), 409, "ROBOT_OFFLINE");
	}

	/** 로봇은 지시를 끝냈는데 서버가 결과를 아직 받지 못했다 (API 4.6, 2026-11-03 결정) */
	@Test
	void resumeBeforeRobotResultArrivesIsConflict() throws Exception {
		Task task = runningTask();
		post("/api/tasks/" + task.getId() + "/stop");
		sendState("IDLE", "ord-" + task.getId() + "-1", "COMPLETED");

		assertError(post("/api/tasks/" + task.getId() + "/resume"), 409, "ORDER_RESULT_PENDING");
	}

	@Test
	void abortReturnsTaskDetail() throws Exception {
		Task task = runningTask();
		assertError(post("/api/tasks/" + task.getId() + "/abort"), 409, "INVALID_TRANSITION");
		post("/api/tasks/" + task.getId() + "/stop");

		HttpResponse<String> response = post("/api/tasks/" + task.getId() + "/abort");

		assertThat(response.statusCode()).isEqualTo(200);
		JsonNode body = JSON.readTree(response.body());
		assertThat(body.get("id").asLong()).isEqualTo(task.getId());
		assertThat(body.get("status").asString()).isEqualTo("ABORTED");
	}

	/** 같은 시각이면 조작이 상태 변경보다 먼저다 (API 4.4) */
	@Test
	void historyShowsOperatorActionsBeforeTheStatusChangeTheyCaused() throws Exception {
		Task task = runningTask();
		clock.advance(Duration.ofSeconds(1));
		post("/api/tasks/" + task.getId() + "/stop");

		JsonNode entries =JSON.readTree(get("/api/tasks/" + task.getId() + "/history").body()).get("entries");

		assertThat(entries).extracting(entry -> entry.get("kind").asString() + ":"
				+ (entry.has("action") ? entry.get("action").asString() : entry.get("to_status").asString()))
			.containsExactly("STATUS:PENDING", "STATUS:RUNNING", "OPERATOR:STOP", "STATUS:HALTED");
		JsonNode stop = entries.get(2);
		assertThat(stop.get("source").asString()).isEqualTo("OPERATOR");
		assertThat(stop.get("result").asString()).isEqualTo("PENDING");
		assertThat(stop.get("user").asString()).as("조작한 운영자").isEqualTo(TestLogin.ADMIN);
		assertThat(stop.get("at").asString()).endsWith("+09:00");
	}

	@Test
	void resultIsSentToControlScreen() throws Exception {
		ControlClient client = ControlClient.connect(port, null, TestLogin.cookieHeader(http));
		clients.add(client);
		client.first();
		Task task = runningTask();
		JsonNode stop = JSON.readTree(post("/api/tasks/" + task.getId() + "/stop").body());
		String actionId = "ia-" + stop.get("operator_action_id").asLong();

		awaitState(robot.state("PAUSED", "ord-" + task.getId() + "-1", "PAUSED",
				List.of(action(actionId, "pause", "FAILED", "NOT_RUNNING"))));

		JsonNode payload = client.next("operator_action.updated").get("payload");
		assertThat(payload.get("operator_action_id").asLong()).isEqualTo(stop.get("operator_action_id").asLong());
		assertThat(payload.get("task_id").asLong()).isEqualTo(task.getId());
		assertThat(payload.get("action").asString()).isEqualTo("STOP");
		assertThat(payload.get("source").asString()).isEqualTo("OPERATOR");
		assertThat(payload.get("result").asString()).isEqualTo("REJECTED");
		assertThat(payload.get("reject_reason").asString()).isEqualTo("NOT_RUNNING");
	}

	@Test
	void notSentAbortIsAlsoSentToControlScreen() throws Exception {
		ControlClient client = ControlClient.connect(port, null, TestLogin.cookieHeader(http));
		clients.add(client);
		client.first();
		Task pending = taskService.create(EQUIPMENT, null);

		assertThat(post("/api/tasks/" + pending.getId() + "/abort").statusCode()).isEqualTo(200);

		JsonNode payload = client.next("operator_action.updated").get("payload");
		assertThat(payload.get("task_id").asLong()).isEqualTo(pending.getId());
		assertThat(payload.get("action").asString()).isEqualTo("ABORT");
		assertThat(payload.get("result").asString()).isEqualTo("NOT_SENT");
		assertThat(payload.get("reject_reason").isNull()).isTrue();
	}

	/** 연결된 로봇이 점검 지시를 실행 중인 작업 */
	private Task runningTask() {
		Task task = startTask(EQUIPMENT);
		sendConnection("ONLINE");
		sendState("AUTO", "ord-" + task.getId() + "-1", "RUNNING");
		await().atMost(WAIT)
			.until(() -> task(task.getId()).getLatestOrder().orElseThrow().getStatus() == OrderStatus.ACCEPTED);
		return task;
	}

	private void assertError(HttpResponse<String> response, int status, String code) {
		assertThat(response.statusCode()).isEqualTo(status);
		assertThat(response.headers().firstValue("Content-Type")).hasValueSatisfying(
				type -> assertThat(type).startsWith("application/problem+json"));
		assertThat(JSON.readTree(response.body()).get("code").asString()).isEqualTo(code);
	}

	private HttpResponse<String> post(String path) throws Exception {
		return http.send(HttpRequest.newBuilder(URI.create("http://localhost:" + port + path))
			.header(TestLogin.CSRF_HEADER, TestLogin.csrf(http))
			.POST(HttpRequest.BodyPublishers.noBody())
			.build(), HttpResponse.BodyHandlers.ofString());
	}

	private HttpResponse<String> get(String path) throws Exception {
		return http.send(HttpRequest.newBuilder(URI.create("http://localhost:" + port + path)).GET().build(),
				HttpResponse.BodyHandlers.ofString());
	}

}
