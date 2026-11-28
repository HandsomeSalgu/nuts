package com.a201.backend.task;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;

import javax.sql.DataSource;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import com.a201.backend.TestEquipment;
import com.a201.backend.TestLogin;
import com.a201.backend.TestcontainersConfiguration;

import jakarta.persistence.EntityManager;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 사람 결과 확인(API 4.8, FR-19)과 점검 요청 처리(API 5장, FR-04).
 * 끝난 작업은 로봇 보고를 서비스에 바로 넣어 만든다. 같은 DB 를 쓰는 다른 테스트가 로봇을 쓸 수 있도록,
 * 끝나지 않은 작업은 테스트가 끝날 때 종료한다.
 */
@Import(TestcontainersConfiguration.class)
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
class TaskReviewApiTests {

	/** 볼트 3개가 등록된 설비 (테스트 설정 config/application.yml a201.bolts) */
	private static final String BOLTED = "eq-lin-01";

	private static final Duration WAIT = Duration.ofSeconds(5);

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private HttpClient http;

	private final List<Long> created = new ArrayList<>();

	@Value("${local.server.port}")
	int port;

	@BeforeEach
	void login() throws Exception {
		http = TestLogin.loggedIn(port);
		TestEquipment.register(jdbc, BOLTED);
	}

	@Autowired
	TaskService taskService;

	@Autowired
	EntityManager entityManager;

	@Autowired
	PlatformTransactionManager transactionManager;

	@Autowired
	DataSource dataSource;

	@Autowired
	JdbcTemplate jdbc;

	@AfterEach
	void abortUnfinished() {
		created.forEach(this::abortIfUnfinished);
	}

	// 1
	@Test
	void completedTaskIsReviewedOnce() throws Exception {
		long id = completed().getId();

		HttpResponse<String> response = post("/api/tasks/" + id + "/review", """
				{ "passed": true, "note": "마킹 일치, 진동 기준선 복귀" }""");

		assertThat(response.statusCode()).isEqualTo(200);
		JsonNode body = JSON.readTree(response.body());
		assertThat(body.get("status").asString()).isEqualTo("COMPLETED");
		JsonNode review = body.get("review");
		assertThat(review.get("passed").asBoolean()).isTrue();
		assertThat(review.get("note").asString()).isEqualTo("마킹 일치, 진동 기준선 복귀");
		assertThat(review.get("reviewed_by").asString()).as("확인한 운영자").isEqualTo(TestLogin.ADMIN);
		assertThat(review.get("reviewed_at").asString()).endsWith("+09:00");
		assertThat(body.get("steps")).as("응답은 작업 상세(4.2)").isNotEmpty();
		assertThat(detail(id).get("review")).isEqualTo(review);
	}

	// 2
	@Test
	void reviewNeedsCompletedTask() throws Exception {
		long pending = track(taskService.create(equipment(), null)).getId();
		long escalated = escalated().getId();
		long dismissed = finished(BOLTED, Map.of(BOLTED + "-b01", RobotVerdict.OK, BOLTED + "-b02", RobotVerdict.OK,
				BOLTED + "-b03", RobotVerdict.OK)).getId();
		assertThat(detail(dismissed).get("status").asString()).isEqualTo("DISMISSED");

		for (long id : List.of(pending, escalated, dismissed)) {
			assertProblem(post("/api/tasks/" + id + "/review", "{ \"passed\": true }"), 409, "INVALID_TRANSITION");
			assertThat(detail(id).get("review").isNull()).isTrue();
		}
	}

	// 3
	@Test
	void secondReviewIsConflictAndKeepsFirst() throws Exception {
		long id = completed().getId();
		post("/api/tasks/" + id + "/review", "{ \"passed\": false, \"note\": \"마킹 어긋남\" }");

		assertProblem(post("/api/tasks/" + id + "/review", "{ \"passed\": true }"), 409, "ALREADY_REVIEWED");

		JsonNode review = detail(id).get("review");
		assertThat(review.get("passed").asBoolean()).isFalse();
		assertThat(review.get("note").asString()).isEqualTo("마킹 어긋남");
	}

	// 4
	@Test
	void badReviewRequestIsBadRequestAndRecordsNothing() throws Exception {
		long id = completed().getId();

		assertProblem(post("/api/tasks/" + id + "/review", "{ \"note\": \"판정 없음\" }"), 400, "INVALID_REQUEST",
				"passed");
		assertProblem(post("/api/tasks/" + id + "/review", note(true, 501)), 400, "INVALID_REQUEST", "note");
		assertThat(detail(id).get("review").isNull()).isTrue();

		assertThat(post("/api/tasks/" + id + "/review", note(true, 500)).statusCode()).as("500자까지").isEqualTo(200);
	}

	// 5
	@Test
	void escalatedTaskIsResolvedOnce() throws Exception {
		long id = escalated().getId();

		HttpResponse<String> response = post("/api/tasks/" + id + "/inspection/resolve", """
				{ "note": "현장 확인, 센서 선 재연결" }""");

		assertThat(response.statusCode()).isEqualTo(200);
		JsonNode body = JSON.readTree(response.body());
		assertThat(body.get("status").asString()).isEqualTo("ESCALATED");
		JsonNode inspection = body.get("inspection");
		assertThat(inspection.get("open").asBoolean()).isFalse();
		assertThat(inspection.get("note").asString()).isEqualTo("현장 확인, 센서 선 재연결");
		assertThat(inspection.get("resolved_by").asString()).as("처리한 운영자")
			.isEqualTo(TestLogin.ADMIN);
		assertThat(inspection.get("resolved_at").asString()).endsWith("+09:00");
		assertThat(detail(id).get("inspection")).isEqualTo(inspection);
	}

	// 6
	@Test
	void resolveNeedsEscalatedTask() throws Exception {
		long pending = track(taskService.create(equipment(), null)).getId();
		long completed = completed().getId();

		for (long id : List.of(pending, completed)) {
			assertProblem(post("/api/tasks/" + id + "/inspection/resolve", "{}"), 409, "INVALID_TRANSITION");
		}
	}

	// 7
	@Test
	void secondResolveIsConflict() throws Exception {
		long id = escalated().getId();
		post("/api/tasks/" + id + "/inspection/resolve", "{ \"note\": \"처음\" }");

		assertProblem(post("/api/tasks/" + id + "/inspection/resolve", "{ \"note\": \"다시\" }"), 409,
				"ALREADY_RESOLVED");

		assertThat(detail(id).get("inspection").get("note").asString()).isEqualTo("처음");
	}

	// 8
	@Test
	void fieldsDependOnStatus() throws Exception {
		long escalated = escalated().getId();
		long completed = completed().getId();
		long pending = track(taskService.create(equipment(), null)).getId();

		JsonNode open = detail(escalated);
		assertThat(open.get("inspection").get("open").asBoolean()).isTrue();
		assertThat(open.get("inspection").get("resolved_by").isNull()).isTrue();
		assertThat(open.get("inspection").get("resolved_at").isNull()).isTrue();
		assertThat(open.get("inspection").get("note").isNull()).isTrue();
		assertThat(open.get("review").isNull()).isTrue();
		assertThat(detail(completed).get("review").isNull()).as("확인 전").isTrue();
		assertThat(detail(completed).get("inspection").isNull()).isTrue();
		assertThat(detail(pending).get("review").isNull()).isTrue();
		assertThat(detail(pending).get("inspection").isNull()).isTrue();

		JsonNode item = item(list("/api/tasks?status=ESCALATED&size=100"), escalated);
		assertThat(item.get("inspection")).as("목록 항목도 상세와 같다").isEqualTo(open.get("inspection"));
		assertThat(item.get("review").isNull()).isTrue();
	}

	// 9
	@Test
	void listFiltersByReviewAndInspection() throws Exception {
		long unreviewed = completed().getId();
		long reviewed = completed().getId();
		post("/api/tasks/" + reviewed + "/review", "{ \"passed\": true }");
		long open = escalated().getId();
		long resolved = escalated().getId();
		post("/api/tasks/" + resolved + "/inspection/resolve", "{}");

		assertThat(ids("/api/tasks?review=PENDING&size=100")).contains(unreviewed).doesNotContain(reviewed, open);
		assertThat(ids("/api/tasks?review=DONE&size=100")).contains(reviewed).doesNotContain(unreviewed, resolved);
		// 점검 요청 목록 (API 5.1)
		assertThat(ids("/api/tasks?status=ESCALATED&inspection=OPEN&size=100")).contains(open)
			.doesNotContain(resolved, unreviewed);
		assertThat(ids("/api/tasks?inspection=RESOLVED&size=100")).contains(resolved).doesNotContain(open);
		assertThat(ids("/api/tasks?status=COMPLETED&inspection=OPEN&size=100")).as("두 조건을 모두 건다").isEmpty();
		assertThat(item(list("/api/tasks?review=DONE&size=100"), reviewed).get("review").get("reviewed_by").asString())
			.as("목록 항목에도 확인한 운영자").isEqualTo(TestLogin.ADMIN);
		assertThat(item(list("/api/tasks?inspection=RESOLVED&size=100"), resolved).get("inspection").get("resolved_by")
			.asString()).isEqualTo(TestLogin.ADMIN);
	}

	// 11
	/**
	 * task-state.md 9장 9번: 판정 뒤 복귀가 실패해 멈춘 작업을 종료하면 판정대로 끝나,
	 * 판정 불가는 점검 요청 목록에 남고 처리할 수 있다 (FR-04).
	 */
	@Test
	void abortWhileOnlyReturnIsLeftKeepsInspectionRequest() throws Exception {
		Task task = track(taskService.create(equipment(), null));
		long id = task.getId();
		RobotOrder inspection = taskService.start(id);
		for (RobotOrder.Step step : inspection.steps()) {
			taskService.recordStepStarted(inspection.orderId(), step.seq(), step.action(), Instant.now());
			taskService.recordStepFinished(inspection.orderId(), TaskTest.succeeded(step.seq(), step.action()));
		}
		RobotOrder ret = taskService.finishOrder(inspection.orderId(), TaskTest.completed()).nextOrder().orElseThrow();
		assertThat(ret.orderType()).isEqualTo(OrderType.RETURN);
		taskService.finishOrder(ret.orderId(),
				new OrderReport(OrderResult.FAILED, ret.steps().getFirst().seq(), FailureCode.NAV_FAILED));
		assertThat(detail(id).get("status").asString()).isEqualTo("HALTED");

		HttpResponse<String> aborted = post("/api/tasks/" + id + "/abort", "{}");

		assertThat(aborted.statusCode()).as(aborted.body()).isEqualTo(200);
		JsonNode body = JSON.readTree(aborted.body());
		assertThat(body.get("status").asString()).as("ABORTED 가 아니라 판정대로").isEqualTo("ESCALATED");
		assertThat(body.get("inspection").get("open").asBoolean()).isTrue();
		assertThat(ids("/api/tasks?status=ESCALATED&inspection=OPEN&size=100")).as("점검 요청 목록 (API 5.1)").contains(id);
		assertThat(post("/api/tasks/" + id + "/inspection/resolve", "{}").statusCode()).isEqualTo(200);
	}

	@Test
	void unknownTaskIsNotFound() throws Exception {
		assertProblem(post("/api/tasks/999999999/review", "{ \"passed\": true }"), 404, "TASK_NOT_FOUND");
		assertProblem(post("/api/tasks/999999999/inspection/resolve", "{}"), 404, "TASK_NOT_FOUND");
	}

	// 12
	@Test
	void concurrentReviewsRecordOnlyOne() throws Exception {
		long id = completed().getId();

		List<CompletableFuture<HttpResponse<String>>> requests = new ArrayList<>();
		try (Connection blocker = dataSource.getConnection()) {
			// 작업 행을 잠가 두 요청이 모두 잠금을 기다리게 한 뒤 풀어, 앞의 확인이 커밋된 뒤에 뒤의 확인이 읽게 한다
			blocker.setAutoCommit(false);
			try (PreparedStatement lock = blocker.prepareStatement("SELECT id FROM task WHERE id = ? FOR UPDATE")) {
				lock.setLong(1, id);
				lock.executeQuery().close();
			}
			for (boolean passed : List.of(true, false)) {
				requests.add(CompletableFuture.supplyAsync(() -> postUnchecked("/api/tasks/" + id + "/review",
						"{ \"passed\": " + passed + " }")));
			}
			// 두 요청이 작업 행 잠금을 기다릴 때까지 (TaskRepository.findByIdForUpdate 의 잠금 SQL)
			await().atMost(WAIT)
				.until(() -> jdbc.queryForObject("""
						SELECT count(*) FROM pg_stat_activity
						WHERE wait_event_type = 'Lock' AND lower(query) LIKE '%from task %update%'""",
						Integer.class) == 2);
			blocker.commit();
		}

		List<Integer> statuses = new ArrayList<>();
		for (CompletableFuture<HttpResponse<String>> request : requests) {
			statuses.add(request.get(WAIT.toSeconds(), TimeUnit.SECONDS).statusCode());
		}
		assertThat(statuses).containsExactlyInAnyOrder(200, 409);
	}

	// --- 준비 ---

	/** 볼트 b01 만 풀림 의심 → 정비 → 복귀로 끝난 COMPLETED 작업 */
	private Task completed() {
		Task task = finished(BOLTED, Map.of(BOLTED + "-b01", RobotVerdict.LOOSE_SUSPECTED, BOLTED + "-b02",
				RobotVerdict.OK, BOLTED + "-b03", RobotVerdict.OK));
		assertThat(task.getStatus()).isEqualTo(TaskStatus.COMPLETED);
		return task;
	}

	/** 볼트가 없는 설비라 판정 불가 → 복귀로 끝난 ESCALATED 작업 (점검 요청) */
	private Task escalated() {
		Task task = finished(equipment(), Map.of());
		assertThat(task.getStatus()).isEqualTo(TaskStatus.ESCALATED);
		return task;
	}

	/**
	 * 작업을 만들고 로봇 보고를 서비스에 바로 넣어 끝까지 진행한다. 모든 단계와 지시는 성공한다.
	 *
	 * @param inspected 점검 결과. 볼트가 있는 설비에서 빠진 볼트는 결과가 없어 판정 불가가 된다. 정비 뒤 확인은 모두 OK
	 */
	private Task finished(String equipmentId, Map<String, RobotVerdict> inspected) {
		Task task = track(taskService.create(equipmentId, null));
		RobotOrder order = taskService.start(task.getId());
		while (order != null) {
			for (RobotOrder.Step step : order.steps()) {
				taskService.recordStepStarted(order.orderId(), step.seq(), step.action(), Instant.now());
				taskService.recordStepFinished(order.orderId(), TaskTest.succeeded(step.seq(), step.action()));
			}
			String orderId = order.orderId();
			switch (order.orderType()) {
				case INSPECTION -> inspected.forEach(
						(boltId, verdict) -> taskService.recordInspection(orderId, TaskTest.inspected(boltId, verdict)));
				case MAINTENANCE -> order.steps().stream()
					.filter(step -> step.action() == StepType.CHECK_BOLT)
					.flatMap(step -> ((List<?>) step.params().get("boltIds")).stream())
					.forEach(boltId -> taskService.recordInspection(orderId,
							TaskTest.inspected((String) boltId, RobotVerdict.OK)));
				case RETURN -> {
				}
			}
			order = taskService.finishOrder(orderId, TaskTest.completed()).nextOrder().orElse(null);
		}
		return taskService.get(task.getId());
	}

	private Task track(Task task) {
		created.add(task.getId());
		return task;
	}

	/** 실패한 테스트가 남긴 작업 때문에 다른 테스트가 ROBOT_BUSY 로 실패하지 않게 한다 */
	private void abortIfUnfinished(long taskId) {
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

	private static String note(boolean passed, int length) {
		return "{ \"passed\": " + passed + ", \"note\": \"" + "가".repeat(length) + "\" }";
	}

	private static void assertProblem(HttpResponse<String> response, int status, String code, String... detailContains)
			throws Exception {
		assertThat(response.statusCode()).as(response.body()).isEqualTo(status);
		JsonNode body = JSON.readTree(response.body());
		assertThat(body.get("code").asString()).isEqualTo(code);
		for (String part : detailContains) {
			assertThat(body.get("detail").asString()).contains(part);
		}
	}

	private JsonNode detail(long id) throws Exception {
		HttpResponse<String> response = get("/api/tasks/" + id);
		assertThat(response.statusCode()).isEqualTo(200);
		return JSON.readTree(response.body());
	}

	private JsonNode list(String path) throws Exception {
		HttpResponse<String> response = get(path);
		assertThat(response.statusCode()).as(path).isEqualTo(200);
		return JSON.readTree(response.body());
	}

	private List<Long> ids(String path) throws Exception {
		List<Long> ids = new ArrayList<>();
		list(path).get("items").forEach(item -> ids.add(item.get("id").asLong()));
		return ids;
	}

	private static JsonNode item(JsonNode page, long id) {
		for (JsonNode item : page.get("items")) {
			if (item.get("id").asLong() == id) {
				return item;
			}
		}
		throw new AssertionError("목록에 작업 " + id + " 이 없다");
	}

	private HttpResponse<String> get(String path) throws Exception {
		return http.send(HttpRequest.newBuilder(uri(path)).GET().build(), HttpResponse.BodyHandlers.ofString());
	}

	private HttpResponse<String> post(String path, String json) throws Exception {
		return http.send(HttpRequest.newBuilder(uri(path))
			.header(TestLogin.CSRF_HEADER, TestLogin.csrf(http))
			.header("Content-Type", "application/json")
			.POST(HttpRequest.BodyPublishers.ofString(json))
			.build(), HttpResponse.BodyHandlers.ofString());
	}

	private HttpResponse<String> postUnchecked(String path, String json) {
		try {
			return post(path, json);
		}
		catch (Exception e) {
			throw new IllegalStateException(e);
		}
	}

	private URI uri(String path) {
		return URI.create("http://localhost:" + port + path);
	}

	private String equipment() {
		return TestEquipment.registerNew(jdbc);
	}

}
