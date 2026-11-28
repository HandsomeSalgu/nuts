package com.a201.backend.robot;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.List;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Value;

import com.a201.backend.TestLogin;
import com.a201.backend.task.InspectionVerdict;
import com.a201.backend.task.ServerStage;
import com.a201.backend.task.Task;
import com.a201.backend.task.TaskStatus;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 운영자 승인 서버 단계와 승인·거절 API (4.13). 로봇 보고는 실제 브로커로 보내고, 승인 뒤 지시가
 * 로봇에 나가는지 본다. 테스트 설정은 승인을 끄므로(config/application.yml) 작업마다 승인을 거치게 바꿔 둔다.
 * 필드 이름은 snake_case, 시각은 KST 다.
 */
class OperatorApprovalTests extends RobotMqttTestBase {

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private static final Duration QUIET = Duration.ofMillis(500);

	private HttpClient http;

	@Value("${local.server.port}")
	int port;

	@BeforeEach
	void login() throws Exception {
		http = TestLogin.loggedIn(port);
	}

	@Test
	void looseVerdictWaitsAndApprovalSendsMaintenance() throws Exception {
		Task task = waitingForApproval();

		assertThat(robot.nextOrder(QUIET)).as("승인 전에는 정비 지시를 보내지 않는다").isNull();
		JsonNode waiting = detail(task.getId());
		assertThat(waiting.get("status").asString()).isEqualTo("RUNNING");
		assertThat(waiting.get("inspection_verdict").asString()).isEqualTo("LOOSE");
		assertThat(waiting.get("approval_required").asBoolean()).isTrue();
		assertThat(waiting.get("server_stage").asString()).isEqualTo("APPROVAL");
		assertThat(waiting.get("server_stage_started_at").asString()).endsWith("+09:00");
		assertThat(waiting.get("approval").isNull()).isTrue();
		assertThat(waiting.get("steps")).hasSize(3);
		JsonNode item = listItem(task.getId());
		assertThat(item.get("server_stage").asString()).as("목록 항목(4.3)에도 보인다").isEqualTo("APPROVAL");
		assertThat(item.get("approval_required").asBoolean()).isTrue();

		clock.advance(Duration.ofSeconds(20));
		HttpResponse<String> response = post("/api/tasks/" + task.getId() + "/approval", """
				{ "approved": true, "note": "마킹 어긋남 확인" }""");

		assertThat(response.statusCode()).isEqualTo(200);
		JsonNode body = JSON.readTree(response.body());
		assertThat(body.get("status").asString()).isEqualTo("RUNNING");
		assertThat(body.get("server_stage").isNull()).isTrue();
		assertThat(body.get("server_stage_started_at").isNull()).isTrue();
		JsonNode approval = body.get("approval");
		assertThat(approval.get("approved").asBoolean()).isTrue();
		assertThat(approval.get("note").asString()).isEqualTo("마킹 어긋남 확인");
		assertThat(approval.get("decided_by").asString()).isEqualTo(TestLogin.ADMIN);
		assertThat(approval.get("decided_at").asString()).endsWith("+09:00");
		assertThat(body.get("orders")).hasSize(2);
		assertThat(body.get("orders").get(1).get("order_type").asString()).isEqualTo("MAINTENANCE");
		assertThat(body.get("orders").get(1).get("status").asString()).isEqualTo("SENT");

		JsonNode maintenance = robot.nextOrder(WAIT).json();
		assertThat(maintenance.get("orderId").asString()).isEqualTo("ord-" + task.getId() + "-2");
		assertThat(maintenance.get("orderType").asString()).isEqualTo("MAINTENANCE");
		assertThat(maintenance.get("bitId").asString()).isEqualTo("HEX3");
		assertThat(maintenance.get("steps")).extracting(step -> step.get("action").asString())
			.containsExactly("CHANGE_BIT", "NAVIGATE", "DOCK", "FASTEN", "CHECK_BOLT");

		JsonNode entries = JSON.readTree(get("/api/tasks/" + task.getId() + "/history").body()).get("entries");
		assertThat(entries).extracting(entry -> entry.get("kind").asString())
			.as("승인은 상태 변경도 운영자 조작(OPERATOR)도 아니다")
			.containsExactly("STATUS", "STATUS", "APPROVAL");
		assertThat(entries.get(2).get("approved").asBoolean()).isTrue();
		assertThat(entries.get(2).get("user").asString()).isEqualTo(TestLogin.ADMIN);
		assertThat(entries.get(2).get("at").asString()).endsWith("+09:00");
	}

	@Test
	void rejectionSendsReturnAndTaskBecomesAnOpenInspectionRequest() throws Exception {
		Task task = waitingForApproval();

		HttpResponse<String> response = post("/api/tasks/" + task.getId() + "/approval", "{ \"approved\": false }");

		assertThat(response.statusCode()).isEqualTo(200);
		JsonNode body = JSON.readTree(response.body());
		assertThat(body.get("approval").get("approved").asBoolean()).isFalse();
		assertThat(body.get("approval").get("note").isNull()).isTrue();
		assertThat(body.get("steps")).extracting(step -> step.get("order_type").asString())
			.containsExactly("INSPECTION", "INSPECTION", "INSPECTION", "RETURN", "RETURN");
		JsonNode returning = robot.nextOrder(WAIT).json();
		String order = returning.get("orderId").asString();
		assertThat(returning.get("orderType").asString()).isEqualTo("RETURN");

		sendState("AUTO", order, "RUNNING");
		sendEvent("ORDER_FINISHED", order, "result", "COMPLETED", "eventCount", 0);

		await().atMost(WAIT).until(() -> task(task.getId()).getStatus() == TaskStatus.ESCALATED);
		JsonNode ended = detail(task.getId());
		assertThat(ended.get("inspection_verdict").asString()).as("판정은 그대로 둔다").isEqualTo("LOOSE");
		assertThat(ended.get("inspection").get("open").asBoolean()).isTrue();
		JsonNode requests = JSON.readTree(get("/api/tasks?status=ESCALATED&inspection=OPEN").body()).get("items");
		assertThat(requests).extracting(request -> request.get("id").asLong())
			.as("점검 요청 목록(5.1)에 나온다")
			.contains(task.getId());
		assertThat(robot.nextOrder(QUIET)).as("정비 지시는 나가지 않았다").isNull();
	}

	@Test
	void decisionIsRejectedUnlessTheTaskIsWaiting() throws Exception {
		Task inspecting = startTask(EQUIPMENT);
		requireApproval(inspecting);

		assertError(post("/api/tasks/" + inspecting.getId() + "/approval", "{ \"approved\": true }"), 409,
				"INVALID_TRANSITION");
		assertError(post("/api/tasks/999999/approval", "{ \"approved\": true }"), 404, "TASK_NOT_FOUND");
		assertError(post("/api/tasks/" + inspecting.getId() + "/approval", "{ \"note\": \"승인 여부 없음\" }"), 400,
				"INVALID_REQUEST");
		assertError(post("/api/tasks/" + inspecting.getId() + "/approval",
				"{ \"approved\": true, \"note\": \"" + "가".repeat(501) + "\" }"), 400, "INVALID_REQUEST");

		finishInspectionWithLooseBolt(inspecting);
		await().atMost(WAIT).until(() -> task(inspecting.getId()).getServerStage() == ServerStage.APPROVAL);
		assertThat(post("/api/tasks/" + inspecting.getId() + "/approval", "{ \"approved\": true }").statusCode())
			.isEqualTo(200);

		assertError(post("/api/tasks/" + inspecting.getId() + "/approval", "{ \"approved\": false }"), 409,
				"INVALID_TRANSITION");
		assertThat(detail(inspecting.getId()).get("approval").get("approved").asBoolean()).as("처음 결정을 지킨다")
			.isTrue();
	}

	/** 승인을 기다리다 중단한 작업은 재개한 뒤에 승인한다. 재개는 지시를 보내지 않고 이어서 기다린다 */
	@Test
	void stoppedWhileWaitingIsApprovedAfterResume() throws Exception {
		Task task = waitingForApproval();
		assertThat(post("/api/tasks/" + task.getId() + "/stop").statusCode()).isEqualTo(202);
		JsonNode stopped = detail(task.getId());
		assertThat(stopped.get("status").asString()).isEqualTo("HALTED");
		assertThat(stopped.get("server_stage").asString()).isEqualTo("APPROVAL");

		assertError(post("/api/tasks/" + task.getId() + "/approval", "{ \"approved\": true }"), 409,
				"INVALID_TRANSITION");

		JsonNode resumed = JSON.readTree(post("/api/tasks/" + task.getId() + "/resume").body());
		assertThat(resumed.get("result").asString()).as("로봇에 보낼 것이 없다").isEqualTo("NOT_SENT");
		assertThat(resumed.get("task_status").asString()).isEqualTo("RUNNING");
		assertThat(robot.nextOrder(QUIET)).isNull();
		assertThat(detail(task.getId()).get("server_stage").asString()).isEqualTo("APPROVAL");

		assertThat(post("/api/tasks/" + task.getId() + "/approval", "{ \"approved\": true }").statusCode())
			.isEqualTo(200);
		assertThat(robot.nextOrder(WAIT).json().get("orderType").asString()).isEqualTo("MAINTENANCE");
	}

	/** 승인을 거치지 않는 작업은 전과 같이 판정 직후 정비 지시를 받는다 (설정을 끈 때) */
	@Test
	void taskWithoutApprovalGetsMaintenanceRightAfterTheVerdict() throws Exception {
		Task task = startTask(EQUIPMENT);

		finishInspectionWithLooseBolt(task);

		assertThat(robot.nextOrder(WAIT).json().get("orderType").asString()).isEqualTo("MAINTENANCE");
		JsonNode body = detail(task.getId());
		assertThat(body.get("approval_required").asBoolean()).isFalse();
		assertThat(body.get("server_stage").isNull()).isTrue();
		assertThat(body.get("approval").isNull()).isTrue();
		assertError(post("/api/tasks/" + task.getId() + "/approval", "{ \"approved\": true }"), 409,
				"INVALID_TRANSITION");
	}

	/** 승인을 거치는 작업이 점검을 마치고(b01 풀림 의심) 승인을 기다린다. 로봇은 연결되어 IDLE 이다 */
	private Task waitingForApproval() {
		Task task = startTask(EQUIPMENT);
		requireApproval(task);
		finishInspectionWithLooseBolt(task);
		await().atMost(WAIT).until(() -> task(task.getId()).getServerStage() == ServerStage.APPROVAL);
		assertThat(task(task.getId()).getInspectionVerdict()).isEqualTo(InspectionVerdict.LOOSE);
		sendState("IDLE", null, null);
		return task;
	}

	/** 서비스는 설정대로 작업을 만들므로(테스트는 끔) 이 작업만 승인을 거치게 바꾼다 */
	private void requireApproval(Task task) {
		assertThat(jdbc.update("UPDATE task SET approval_required = true WHERE id = ?", task.getId())).isEqualTo(1);
	}

	private void finishInspectionWithLooseBolt(Task task) {
		String order = "ord-" + task.getId() + "-1";
		sendConnection("ONLINE");
		sendState("AUTO", order, "RUNNING");
		inspected(order, "eq-lin-01-b01", "MISALIGNED", "LOOSE_SUSPECTED");
		inspected(order, "eq-lin-01-b02", "ALIGNED", "OK");
		inspected(order, "eq-lin-01-b03", "ALIGNED", "OK");
		sendEvent("ORDER_FINISHED", order, "result", "COMPLETED", "eventCount", 3);
	}

	private void inspected(String order, String boltId, String torqueMark, String verdict) {
		sendEvent("INSPECTION_RESULT", order, "equipmentId", EQUIPMENT, "boltId", boltId, "torqueMark", torqueMark,
				"robotVerdict", verdict, "evidence", List.of());
	}

	private JsonNode detail(long taskId) throws Exception {
		return JSON.readTree(get("/api/tasks/" + taskId).body());
	}

	private JsonNode listItem(long taskId) throws Exception {
		for (JsonNode item : JSON.readTree(get("/api/tasks?status=RUNNING").body()).get("items")) {
			if (item.get("id").asLong() == taskId) {
				return item;
			}
		}
		throw new AssertionError("작업 " + taskId + " 이 목록에 없다");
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

	private HttpResponse<String> post(String path, String json) throws Exception {
		return http.send(HttpRequest.newBuilder(URI.create("http://localhost:" + port + path))
			.header("Content-Type", "application/json")
			.header(TestLogin.CSRF_HEADER, TestLogin.csrf(http))
			.POST(HttpRequest.BodyPublishers.ofString(json))
			.build(), HttpResponse.BodyHandlers.ofString());
	}

	private HttpResponse<String> get(String path) throws Exception {
		return http.send(HttpRequest.newBuilder(URI.create("http://localhost:" + port + path)).GET().build(),
				HttpResponse.BodyHandlers.ofString());
	}

}
