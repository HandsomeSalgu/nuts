package com.a201.backend.task;

import static org.assertj.core.api.Assertions.assertThat;

import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.context.annotation.Import;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import com.a201.backend.TestEquipment;
import com.a201.backend.TestLogin;
import com.a201.backend.TestcontainersConfiguration;
import com.a201.backend.web.PageResponse;

import jakarta.persistence.EntityManager;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 작업 목록·상세·타임라인 조회 API.
 * 같은 DB 를 쓰는 다른 테스트가 로봇을 쓸 수 있도록, 시작한 작업은 테스트가 끝나기 전에 종료한다.
 */
@Import(TestcontainersConfiguration.class)
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
class TaskQueryApiTests {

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

	@Autowired
	TaskService taskService;

	@Autowired
	EntityManager entityManager;

	@Autowired
	PlatformTransactionManager transactionManager;

	@Test
	void detailShowsAttemptsOfEachStep() throws Exception {
		long id = taskService.create(equipment(), null).getId();
		try {
			RobotOrder order = taskService.start(id);
			taskService.recordStepStarted(order.orderId(), 1, StepType.NAVIGATE, Instant.parse("2026-10-29T01:00:00Z"));
			taskService.recordStepFinished(order.orderId(), new StepReport(1, StepType.NAVIGATE, StepOutcome.FAILED,
					3, FailureCode.NAV_FAILED, "경로가 막힘", null, null, null));

			JsonNode body = JSON.readTree(get("/api/tasks/" + id).body());

			assertThat(body.get("inspection_verdict").isNull()).as("판정 전").isTrue();
			assertThat(body.get("bolts")).as("체결 볼트 표에 없는 설비").isEmpty();
			JsonNode sent = body.get("orders").get(0);
			assertThat(sent.get("order_id").asString()).isEqualTo(order.orderId());
			assertThat(sent.get("order_type").asString()).isEqualTo("INSPECTION");
			assertThat(sent.get("status").asString()).as("단계 보고는 수락으로도 본다").isEqualTo("ACCEPTED");
			assertThat(sent.get("accepted_at").asString()).endsWith("+09:00");
			assertThat(sent.get("sent_at").asString()).endsWith("+09:00");
			JsonNode navigate = body.get("steps").get(0);
			assertThat(navigate.get("order_type").asString()).isEqualTo("INSPECTION");
			assertThat(navigate.get("params").get("target").asString()).as("params 는 camelCase 그대로")
					.endsWith(".dock");
			assertThat(body.get("steps").get(1).get("params").has("equipmentId")).isTrue();
			assertThat(navigate.get("status").asString()).isEqualTo("FAILED");
			assertThat(navigate.get("attempts")).hasSize(1);
			JsonNode attempt = navigate.get("attempts").get(0);
			assertThat(attempt.get("attempt").asInt()).isEqualTo(1);
			assertThat(attempt.get("order_id").asString()).isEqualTo(order.orderId());
			assertThat(attempt.get("outcome").asString()).isEqualTo("FAILED");
			assertThat(attempt.get("retries").asInt()).isEqualTo(3);
			assertThat(attempt.get("failure_code").asString()).isEqualTo("NAV_FAILED");
			assertThat(attempt.get("detail").asString()).isEqualTo("경로가 막힘");
			assertThat(attempt.get("started_at").asString()).endsWith("+09:00");
			assertThat(attempt.get("received_at").asString()).endsWith("+09:00");
			assertThat(attempt.get("halt_reason").isNull()).as("값이 없는 필드도 null 로 보낸다").isTrue();
			assertThat(attempt.get("halted_at").isNull()).isTrue();
			assertThat(body.get("steps").get(1).get("attempts")).as("시작하지 않은 단계").isEmpty();
		}
		finally {
			abort(id);
		}
	}

	@Test
	void historyListsStatusChangesInOrder() throws Exception {
		long id = taskService.create(equipment(), null).getId();
		try {
			RobotOrder order = taskService.start(id);
			taskService.finishOrder(order.orderId(), new OrderReport(OrderResult.FAILED, 1, FailureCode.NAV_FAILED));
		}
		finally {
			abort(id);
		}

		HttpResponse<String> response = get("/api/tasks/" + id + "/history");

		assertThat(response.statusCode()).isEqualTo(200);
		JsonNode body = JSON.readTree(response.body());
		assertThat(body.get("task_id").asLong()).isEqualTo(id);
		JsonNode entries = body.get("entries");
		assertThat(entries).hasSize(4);
		assertThat(entries).allSatisfy(entry -> {
			assertThat(entry.get("kind").asString()).isEqualTo("STATUS");
			assertThat(entry.get("at").asString()).endsWith("+09:00");
		});
		assertThat(entries.get(0).get("from_status").isNull()).isTrue();
		assertThat(entries).extracting(entry -> entry.get("to_status").asString())
				.containsExactly("PENDING", "RUNNING", "HALTED", "ABORTED");
		assertThat(entries.get(2).get("reason").asString()).isEqualTo("NAV_FAILED");
		assertThat(entries.get(3).get("from_status").asString()).isEqualTo("HALTED");
	}

	@Test
	void cleanupEndsTaskLeftRunning() throws Exception {
		long id = taskService.create(equipment(), null).getId();
		taskService.start(id);

		abort(id);

		JsonNode body = JSON.readTree(get("/api/tasks/" + id).body());
		assertThat(body.get("status").asString()).isEqualTo("ABORTED");
		assertThat(body.get("halt_reason").asString()).as("멈춘 뒤 종료한 작업에는 멈춘 이유가 남는다 (API 4.2)")
				.isEqualTo("STOP_REQUESTED");
	}

	@Test
	void historyOfUnknownTaskIsNotFound() throws Exception {
		HttpResponse<String> response = get("/api/tasks/999999999/history");

		assertThat(response.statusCode()).isEqualTo(404);
		assertThat(JSON.readTree(response.body()).get("code").asString()).isEqualTo("TASK_NOT_FOUND");
	}

	@Test
	void listFiltersByEquipmentStatusAndCreatedTimeNewestFirst() throws Exception {
		String equipment = equipment();
		Task first = taskService.create(equipment, null);
		abort(first.getId());
		Task second = taskService.create(equipment, null);
		abort(second.getId());
		Task third = taskService.create(equipment, null);
		String base = "/api/tasks?equipment_id=" + equipment;

		JsonNode all = list(base);
		assertThat(all.get("total").asLong()).isEqualTo(3);
		assertThat(all.get("page").asInt()).isZero();
		assertThat(all.get("size").asInt()).as("기본 size").isEqualTo(20);
		assertThat(ids(all)).as("최근 생성 순").containsExactly(third.getId(), second.getId(), first.getId());

		JsonNode pending = list(base + "&status=PENDING");
		assertThat(ids(pending)).containsExactly(third.getId());
		JsonNode item = pending.get("items").get(0);
		assertThat(item.get("current_step").asString()).isEqualTo("NAVIGATE");
		assertThat(item.get("equipment_id").asString()).isEqualTo(equipment);
		assertThat(item.get("created_at").asString()).endsWith("+09:00");
		assertThat(item.has("steps")).as("목록 항목은 단계를 싣지 않는다").isFalse();
		assertThat(item.has("orders")).isFalse();
		assertThat(item.get("inspection_verdict").isNull()).isTrue();
		assertThat(item.get("finished_at").isNull()).isTrue();

		assertThat(list(base + "&status=PENDING,ABORTED").get("total").asLong()).isEqualTo(3);
		assertThat(list(base + "&status=RUNNING").get("total").asLong()).isZero();
		assertThat(ids(list(base + "&status=PENDING,"))).as("쉼표 사이 빈 항목은 뺀다").containsExactly(third.getId());
		assertThat(list(base + "&status=,").get("total").asLong()).as("빈 항목뿐이면 조건 없음").isEqualTo(3);
		assertThat(list("/api/tasks?equipment_id=" + equipment.toUpperCase()).get("total").asLong())
				.as("설비 ID 는 정규화해서 찾는다").isEqualTo(3);

		// DB 에 저장된(마이크로초) 생성 시각을 응답에서 그대로 가져와 경계로 쓴다
		String secondCreated = query(all.get("items").get(1).get("created_at").asString());
		assertThat(ids(list(base + "&from=" + secondCreated))).as("from 은 그 시각 포함")
				.containsExactly(third.getId(), second.getId());
		assertThat(ids(list(base + "&to=" + secondCreated))).as("to 는 그 시각 제외")
				.containsExactly(first.getId());

		JsonNode firstPage = list(base + "&size=2");
		assertThat(ids(firstPage)).containsExactly(third.getId(), second.getId());
		assertThat(firstPage.get("total").asLong()).isEqualTo(3);
		assertThat(ids(list(base + "&size=2&page=1"))).containsExactly(first.getId());

		abort(third.getId());
	}

	@Test
	void badListQueriesAreBadRequest() throws Exception {
		assertProblem("/api/tasks?size=101", "INVALID_REQUEST", "size");
		assertProblem("/api/tasks?size=0", "INVALID_REQUEST", "size");
		assertProblem("/api/tasks?page=-1", "INVALID_REQUEST", "page");
		// 조회 시작 위치(page × size)가 int 를 넘는 page
		assertProblem("/api/tasks?page=107374183&size=20", "INVALID_REQUEST", "page");
		assertProblem("/api/tasks?page=" + (PageResponse.MAX_PAGE + 1), "INVALID_REQUEST", "page");
		assertThat(list("/api/tasks?page=" + PageResponse.MAX_PAGE + "&size=" + PageResponse.MAX_SIZE)
				.get("items")).as("가장 큰 page 와 size").isEmpty();
		assertProblem("/api/tasks?status=PENDING,NOPE", "INVALID_REQUEST", "status");
		// 같은 쿼리를 여러 번 넣으면 값이 배열로 온다. 설명에 배열 객체 이름이 아니라 값을 보여준다
		assertProblem("/api/tasks?status=PENDING&status=NOPE", "INVALID_REQUEST", "PENDING,NOPE");
		assertProblem("/api/tasks?review=NOPE", "INVALID_REQUEST", "review");
		assertProblem("/api/tasks?status=ESCALATED&inspection=CLOSED", "INVALID_REQUEST", "inspection");
		assertThat(list("/api/tasks?review=&inspection=&size=1").get("size").asInt()).as("빈 값은 조건 없음").isEqualTo(1);
		assertProblem("/api/tasks?from=2026-10-21T10:40:00", "INVALID_REQUEST", "from");
		// 인코딩하지 않은 + 는 공백으로 읽혀 형식이 틀린 시각이 된다
		assertProblem("/api/tasks?to=2026-10-21T10:40:00+09:00", "INVALID_REQUEST", "to");
		assertProblem("/api/tasks?equipment_id=eq/01", "INVALID_EQUIPMENT_ID", "eq/01");
	}

	private void assertProblem(String path, String code, String detailContains) throws Exception {
		HttpResponse<String> response = get(path);
		assertThat(response.statusCode()).as(path).isEqualTo(400);
		JsonNode body = JSON.readTree(response.body());
		assertThat(body.get("code").asString()).as(path).isEqualTo(code);
		assertThat(body.get("detail").asString()).as(path).contains(detailContains);
	}

	private JsonNode list(String path) throws Exception {
		HttpResponse<String> response = get(path);
		assertThat(response.statusCode()).as(path).isEqualTo(200);
		return JSON.readTree(response.body());
	}

	private static List<Long> ids(JsonNode page) {
		List<Long> ids = new ArrayList<>();
		for (JsonNode item : page.get("items")) {
			ids.add(item.get("id").asLong());
		}
		return ids;
	}

	/** 쿼리의 + 는 공백으로 읽히므로 %2B 로 인코딩한다 */
	private static String query(String value) {
		return URLEncoder.encode(value, StandardCharsets.UTF_8);
	}

	/**
	 * 작업을 끝내 로봇을 비운다. 종료는 시작 전·멈춘 작업만 되므로, RUNNING 이면 먼저 멈춘다
	 * (단계 실패만으로는 멈추지 않고, 테스트가 중간에 실패해 남을 수도 있다).
	 * 여기서 다시 예외가 나면 원래 실패가 가려지고 다른 테스트가 ROBOT_BUSY 로 줄줄이 실패한다.
	 */
	private void abort(long taskId) {
		new TransactionTemplate(transactionManager).executeWithoutResult(status -> {
			Task task = entityManager.find(Task.class, taskId);
			Instant now = Instant.now();
			if (task.getStatus() == TaskStatus.RUNNING) {
				task.halt(FailureCode.STOP_REQUESTED, now);
			}
			if (!task.getStatus().isTerminal()) {
				task.abort(now);
			}
		});
	}

	private HttpResponse<String> get(String path) throws Exception {
		return http.send(HttpRequest.newBuilder(URI.create("http://localhost:" + port + path)).GET().build(),
				HttpResponse.BodyHandlers.ofString());
	}

	private String equipment() {
		return TestEquipment.registerNew(jdbc);
	}

}
