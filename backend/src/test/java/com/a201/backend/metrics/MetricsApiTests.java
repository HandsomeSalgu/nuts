package com.a201.backend.metrics;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.context.annotation.Import;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

import com.a201.backend.TestEquipment;
import com.a201.backend.TestLogin;
import com.a201.backend.TestcontainersConfiguration;
import com.a201.backend.task.FailureCode;
import com.a201.backend.task.InspectionReport;
import com.a201.backend.task.OrderReport;
import com.a201.backend.task.OrderResult;
import com.a201.backend.task.RobotOrder;
import com.a201.backend.task.RobotVerdict;
import com.a201.backend.task.StepOutcome;
import com.a201.backend.task.StepReport;
import com.a201.backend.task.StepType;
import com.a201.backend.task.Task;
import com.a201.backend.task.TaskService;
import com.a201.backend.task.TaskStatus;
import com.a201.backend.task.TaskStep;
import com.a201.backend.task.TorqueMark;

import jakarta.persistence.EntityManager;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 검증 지표 내려받기(API 4.10~4.12)와 서버 밖 개입 기록(API 4.9).
 * 작업은 로봇 보고를 서비스에 바로 넣어 끝까지 진행한다. MVP 시나리오처럼 FASTEN 만 실측이고 다른 단계는 detail 이
 * "STUB" 으로 시작한다. 회차는 생성 시각으로 고르므로 테스트마다 시작 시각부터 지금까지를 조회한다.
 */
@Import(TestcontainersConfiguration.class)
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
class MetricsApiTests {

	/** 볼트 3개가 등록된 설비 (테스트 설정 a201.bolts) */
	private static final String BOLTED = "eq-lin-01";

	private static final ZoneId KST = ZoneId.of("Asia/Seoul");

	/** FASTEN 이 보고하는 소요 시간 */
	private static final long FASTEN_MILLIS = 12_500;

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private HttpClient http;

	private Instant testStart;

	private final List<Long> created = new ArrayList<>();

	@Value("${local.server.port}")
	int port;

	@Autowired
	TaskService taskService;

	@Autowired
	EntityManager entityManager;

	@Autowired
	PlatformTransactionManager transactionManager;

	@Autowired
	JdbcTemplate jdbc;

	@BeforeEach
	void login() throws Exception {
		http = TestLogin.loggedIn(port);
		testStart = Instant.now().minusMillis(1);
	}

	@AfterEach
	void abortUnfinished() {
		created.forEach(this::abortIfUnfinished);
	}

	// 1
	@Test
	void trialsCsvJudgesEachTaskInOrder() throws Exception {
		long success = reviewed(completed(0), true);
		long operator = reviewed(completed(0), true);
		operatorAction(operator, "STOP", "OPERATOR");
		operatorAction(operator, "RESUME", "OPERATOR");
		long serverPause = reviewed(completed(0), true);
		operatorAction(serverPause, "STOP", "SERVER");
		long notReviewed = completed(0);
		long reviewFailed = reviewed(completed(0), false);
		long aborted = aborted();
		long retried = reviewed(completed(4), true);

		HttpResponse<byte[]> response = download("/api/metrics/trials.csv");

		assertThat(response.statusCode()).isEqualTo(200);
		assertThat(response.headers().firstValue("Content-Type")).hasValue("text/csv;charset=UTF-8");
		assertThat(response.headers().firstValue("Content-Disposition").orElseThrow())
			.startsWith("attachment; filename=\"trials_")
			.endsWith(".csv\"");
		assertThat(response.body()).as("엑셀이 UTF-8 로 열도록 BOM").startsWith(0xEF, 0xBB, 0xBF);
		Map<Long, Map<String, String>> rows = byTask(response);
		assertThat(rows.keySet()).as("생성 순서").containsExactly(success, operator, serverPause, notReviewed,
				reviewFailed, aborted, retried);

		assertRow(rows.get(success), "성공", "");
		assertThat(rows.get(success)).containsEntry("최종 상태", "COMPLETED")
			.containsEntry("결과 확인", "통과")
			.containsEntry("운영자 조작 횟수", "0")
			.containsEntry("서버 밖 개입 횟수", "0")
			.containsEntry("이상 신호 데이터 출처", "");
		assertThat(rows.get(success).get("시작 시각")).matches("\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}:\\d{2}");
		assertThat(rows.get(success).get("소요 시간(초)")).matches("\\d+\\.\\d{3}");
		assertRow(rows.get(operator), "부분성공", "운영자 중단 1회; 운영자 재개 1회");
		assertThat(rows.get(operator)).containsEntry("운영자 조작 횟수", "2");
		assertRow(rows.get(serverPause), "성공", "");
		assertThat(rows.get(serverPause)).as("서버가 보낸 pause 는 사람 개입이 아니다").containsEntry("운영자 조작 횟수", "0");
		assertRow(rows.get(notReviewed), "판정 대기", "결과 확인 전");
		assertThat(rows.get(notReviewed)).containsEntry("결과 확인", "");
		assertRow(rows.get(reviewFailed), "실패", "결과 확인 불합격");
		assertRow(rows.get(aborted), "실패", "ABORTED");
		assertThat(rows.get(aborted)).doesNotContainEntry("끝 시각", "").containsEntry("로봇 자동 재시도 합", "0");
		int fasten = fastenSeq(retried);
		assertRow(rows.get(retried), "실패", "단계 " + fasten + " FASTEN 재시도 4회");
		assertThat(rows.get(retried)).containsEntry("로봇 자동 재시도 합", "4");

		JsonNode summary = summary();
		assertThat(summary.get("trials").asInt()).isEqualTo(7);
		JsonNode verdicts = summary.get("verdicts");
		assertThat(verdicts.get("success").asInt()).isEqualTo(2);
		assertThat(verdicts.get("partial").asInt()).isEqualTo(1);
		assertThat(verdicts.get("failure").asInt()).isEqualTo(3);
		assertThat(verdicts.get("pending").asInt()).isEqualTo(1);
		assertThat(summary.get("success_rate").asDouble()).as("성공 / 회차, 부분성공은 넣지 않는다").isEqualTo(0.286);
		assertThat(summary.get("retries").asInt()).isEqualTo(4);
		assertThat(summary.get("from").asString()).endsWith("+09:00");
	}

	// 2
	@Test
	void stubIsJudgedByDetailOfEachAttempt() throws Exception {
		long id = reviewed(completed(1), true);
		int fasten = fastenSeq(id);

		List<Map<String, String>> rows = records(download("/api/metrics/steps.csv"));

		assertThat(rows).isNotEmpty().allSatisfy(row -> assertThat(row).containsEntry("작업 ID", String.valueOf(id)));
		Map<String, String> fastenRow = rows.stream()
			.filter(row -> row.get("단계").equals("FASTEN"))
			.findFirst()
			.orElseThrow();
		assertThat(fastenRow).containsEntry("단계 번호", String.valueOf(fasten))
			.containsEntry("지시", "MAINTENANCE")
			.containsEntry("묶음", "작업")
			.containsEntry("시도", "1")
			.containsEntry("측정", "실측")
			.containsEntry("결과", "SUCCEEDED")
			.containsEntry("재시도", "1")
			.containsEntry("소요 시간(초)", "12.500")
			.containsEntry("상세", "체결 완료");
		assertThat(rows).filteredOn(row -> !row.get("단계").equals("FASTEN"))
			.isNotEmpty()
			.allSatisfy(row -> assertThat(row).containsEntry("측정", "stub").containsEntry("상세", "STUB: 생략"));
		assertThat(rows).extracting(row -> row.get("묶음")).contains("이동", "교체", "점검");

		JsonNode groups = summary().get("groups");
		assertThat(groups).extracting(group -> group.get("group").asString())
			.containsExactly("MOVE", "CHANGE", "WORK", "CHECK");
		JsonNode move = groups.get(0);
		assertThat(move.get("name").asString()).isEqualTo("이동");
		assertThat(move.get("stub_attempts").asInt()).isPositive().isEqualTo(move.get("attempts").asInt());
		assertThat(move.get("measured").isNull()).as("stub 뿐이면 성공률·시간을 내지 않는다").isTrue();
		JsonNode work = groups.get(2).get("measured");
		assertThat(work.get("attempts").asInt()).isEqualTo(1);
		assertThat(work.get("ended").asInt()).isEqualTo(1);
		assertThat(work.get("succeeded").asInt()).isEqualTo(1);
		assertThat(work.get("success_rate").asDouble()).isEqualTo(1.0);
		assertThat(work.get("avg_seconds").asDouble()).isEqualTo(12.5);
		assertThat(work.get("max_seconds").asDouble()).isEqualTo(12.5);
		assertThat(work.get("retries").asInt()).isEqualTo(1);
	}

	// 3
	@Test
	void interventionMakesPartialSuccessUntilDeleted() throws Exception {
		long id = reviewed(completed(0), true);
		int fasten = fastenSeq(id);

		HttpResponse<String> recorded = send("POST", "/api/tasks/" + id + "/interventions", """
				{ "phase": "STEP", "step_seq": %d, "type": "TOOL_FITTED", "note": "소켓이 빠져 \\"다시\\" 끼움, 1회" }"""
			.formatted(fasten));
		send("POST", "/api/tasks/" + id + "/interventions", """
				{ "phase": "BEFORE", "type": "ROBOT_MOVED" }""");

		assertThat(recorded.statusCode()).as(recorded.body()).isEqualTo(201);
		JsonNode body = JSON.readTree(recorded.body());
		long interventionId = body.get("id").asLong();
		assertThat(recorded.headers().firstValue("Location"))
			.hasValue("/api/tasks/" + id + "/interventions/" + interventionId);
		assertThat(body.get("task_id").asLong()).isEqualTo(id);
		assertThat(body.get("phase").asString()).isEqualTo("STEP");
		assertThat(body.get("step_seq").asInt()).isEqualTo(fasten);
		assertThat(body.get("type").asString()).isEqualTo("TOOL_FITTED");
		assertThat(body.get("recorded_at").asString()).endsWith("+09:00");
		assertThat(body.get("recorded_by").asString()).as("기록한 운영자").isEqualTo(TestLogin.ADMIN);
		JsonNode list = JSON.readTree(send("GET", "/api/tasks/" + id + "/interventions", null).body());
		assertThat(list).extracting(item -> item.get("type").asString()).containsExactly("TOOL_FITTED", "ROBOT_MOVED");
		assertThat(list.get(1).get("step_seq").isNull()).isTrue();

		Map<String, String> trial = byTask(download("/api/metrics/trials.csv")).get(id);
		assertRow(trial, "부분성공", "서버 밖 개입 2회");
		assertThat(trial).containsEntry("서버 밖 개입 횟수", "2")
			.containsEntry("서버 밖 개입 내용", "단계 " + fasten + " FASTEN: 비트·공구를 끼워 줌 (소켓이 빠져 \"다시\" 끼움, 1회); "
					+ "작업 시작 전: 로봇을 손으로 옮김");
		assertThat(records(download("/api/metrics/steps.csv")))
			.filteredOn(row -> !row.get("서버 밖 개입").isEmpty())
			.singleElement()
			.satisfies(row -> assertThat(row).containsEntry("단계", "FASTEN")
				.containsEntry("서버 밖 개입", "비트·공구를 끼워 줌 (소켓이 빠져 \"다시\" 끼움, 1회)"));
		assertThat(summary().get("verdicts").get("partial").asInt()).isEqualTo(1);

		send("DELETE", "/api/tasks/" + id + "/interventions/" + interventionId, null);
		HttpResponse<String> deleted = send("DELETE", "/api/tasks/" + id + "/interventions/"
				+ list.get(1).get("id").asLong(), null);

		assertThat(deleted.statusCode()).isEqualTo(204);
		assertThat(JSON.readTree(send("GET", "/api/tasks/" + id + "/interventions", null).body())).isEmpty();
		assertRow(byTask(download("/api/metrics/trials.csv")).get(id), "성공", "");
	}

	// 4
	@Test
	void badInterventionIsRejected() throws Exception {
		long id = reviewed(completed(0), true);
		long pending = track(taskService.create(equipment(), null)).getId();
		String path = "/api/tasks/" + id + "/interventions";

		assertProblem(send("POST", "/api/tasks/" + pending + "/interventions", """
				{ "phase": "BEFORE", "type": "OTHER" }"""), 409, "INVALID_TRANSITION");
		assertProblem(send("POST", path, """
				{ "phase": "STEP", "type": "OTHER" }"""), 400, "INVALID_REQUEST", "step_seq");
		assertProblem(send("POST", path, """
				{ "phase": "AFTER", "step_seq": 1, "type": "OTHER" }"""), 400, "INVALID_REQUEST", "step_seq");
		assertProblem(send("POST", path, """
				{ "phase": "STEP", "step_seq": 99, "type": "OTHER" }"""), 400, "INVALID_REQUEST", "단계 99");
		assertProblem(send("POST", path, """
				{ "phase": "BEFORE", "type": "HAND_WAVE" }"""), 400, "INVALID_REQUEST");
		assertProblem(send("POST", path, """
				{ "type": "OTHER" }"""), 400, "INVALID_REQUEST", "phase");
		assertProblem(send("POST", path, "{ \"phase\": \"BEFORE\", \"type\": \"OTHER\", \"note\": \"" + "가".repeat(501)
				+ "\" }"), 400, "INVALID_REQUEST", "note");
		assertProblem(send("POST", "/api/tasks/999999999/interventions", """
				{ "phase": "BEFORE", "type": "OTHER" }"""), 404, "TASK_NOT_FOUND");
		assertProblem(send("DELETE", path + "/999999999", null), 404, "INTERVENTION_NOT_FOUND");
		assertThat(JSON.readTree(send("GET", path, null).body())).as("아무것도 남지 않는다").isEmpty();
		assertThatThrownBy(() -> jdbc.update("""
				INSERT INTO task_intervention (task_id, phase, step_seq, type, recorded_at)
				VALUES (?, 'BEFORE', 1, 'OTHER', now())""", id))
			.as("서비스를 거치지 않아도 단계 밖 기록에 단계 번호를 넣을 수 없다")
			.isInstanceOf(DataIntegrityViolationException.class)
			.hasMessageContaining("task_intervention_step_check");
	}

	// 5
	@Test
	void rangeTakesKstWithoutOffsetAndRejectsBadValues() throws Exception {
		long id = reviewed(completed(0), true);
		LocalDateTime from = LocalDateTime.ofInstant(testStart, KST).truncatedTo(ChronoUnit.SECONDS);
		LocalDateTime to = LocalDateTime.ofInstant(Instant.now(), KST).plusSeconds(1);

		HttpResponse<byte[]> response = http.send(HttpRequest.newBuilder(uri("/api/metrics/trials.csv?from=" + from
				+ "&to=" + to)).GET().build(), HttpResponse.BodyHandlers.ofByteArray());

		assertThat(response.statusCode()).isEqualTo(200);
		assertThat(byTask(response)).containsOnlyKeys(id);
		String nothing = "?from=2000-01-01T00:00&to=2000-01-02T00:00";
		assertThat(records(http.send(HttpRequest.newBuilder(uri("/api/metrics/trials.csv" + nothing)).GET().build(),
				HttpResponse.BodyHandlers.ofByteArray()))).as("머리글만").isEmpty();
		JsonNode empty = JSON.readTree(send("GET", "/api/metrics/summary" + nothing, null).body());
		assertThat(empty.get("trials").asInt()).isZero();
		assertThat(empty.get("success_rate").isNull()).isTrue();
		assertThat(empty.get("groups")).hasSize(4).allSatisfy(group -> assertThat(group.get("measured").isNull()).isTrue());
		assertProblem(send("GET", "/api/metrics/summary?from=" + to + "&to=" + from, null), 400, "INVALID_REQUEST",
				"from 은 to 보다 앞");
		assertProblem(send("GET", "/api/metrics/steps.csv?from=yesterday&to=" + to, null), 400, "INVALID_REQUEST",
				"from 값의 형식");
		assertProblem(send("GET", "/api/metrics/trials.csv?from=" + from, null), 400, "INVALID_REQUEST");
		HttpResponse<String> anonymous = TestLogin.client()
			.send(HttpRequest.newBuilder(uri("/api/metrics/trials.csv?from=" + from + "&to=" + to)).GET().build(),
					HttpResponse.BodyHandlers.ofString());
		assertThat(anonymous.statusCode()).as("관제 화면에 로그인한 브라우저만 받는다").isEqualTo(401);
	}

	// 6
	/** 회차 표의 데이터 출처는 원인 이상 이벤트의 source (NFR-04, ERD 6장). 직접 만든 작업은 빈칸 */
	@Test
	void trialsCsvShowsDataSourceOfCauseEvent() throws Exception {
		String equipment = equipment();
		Long eventId = jdbc.queryForObject("""
				INSERT INTO anomaly_event (equipment_id, external_id, level, source, disposition, detected_at, received_at)
				VALUES (?, ?, 'CRITICAL', 'MOCK', 'TASK_CREATED', now(), now()) RETURNING id""", Long.class, equipment,
				UUID.randomUUID().toString());
		long fromEvent = aborted(equipment, eventId);
		long direct = aborted();

		Map<Long, Map<String, String>> rows = byTask(download("/api/metrics/trials.csv"));

		assertThat(rows.get(fromEvent)).containsEntry("이상 신호 데이터 출처", "MOCK");
		assertThat(rows.get(direct)).as("원인 이벤트 없이 직접 만든 작업").containsEntry("이상 신호 데이터 출처", "");
	}

	// --- 준비 ---

	/**
	 * 볼트 b01 만 풀림 의심 → 정비 → 복귀로 끝난 COMPLETED 작업. MVP 시나리오처럼 FASTEN 만 실측으로,
	 * 나머지 단계는 detail 을 "STUB" 으로 시작해 보고한다.
	 *
	 * @param fastenRetries FASTEN 이 보고하는 자동 재시도 횟수
	 */
	private long completed(int fastenRetries) {
		Task task = track(taskService.create(TestEquipment.register(jdbc, BOLTED), null));
		Instant start = Instant.now();
		RobotOrder order = taskService.start(task.getId());
		while (order != null) {
			String orderId = order.orderId();
			for (RobotOrder.Step step : order.steps()) {
				taskService.recordStepStarted(orderId, step.seq(), step.action(), start);
				taskService.recordStepFinished(orderId, step.action() == StepType.FASTEN
						? new StepReport(step.seq(), step.action(), StepOutcome.SUCCEEDED, fastenRetries, null,
								"체결 완료", start, start.plusMillis(FASTEN_MILLIS), null)
						: new StepReport(step.seq(), step.action(), StepOutcome.SUCCEEDED, 0, null, "STUB: 생략",
								start, start.plusSeconds(1), null));
			}
			switch (order.orderType()) {
				case INSPECTION -> {
					inspect(orderId, BOLTED + "-b01", RobotVerdict.LOOSE_SUSPECTED);
					inspect(orderId, BOLTED + "-b02", RobotVerdict.OK);
					inspect(orderId, BOLTED + "-b03", RobotVerdict.OK);
				}
				case MAINTENANCE -> order.steps()
					.stream()
					.filter(step -> step.action() == StepType.CHECK_BOLT)
					.flatMap(step -> ((List<?>) step.params().get("boltIds")).stream())
					.forEach(boltId -> inspect(orderId, (String) boltId, RobotVerdict.OK));
				case RETURN -> {
				}
			}
			order = taskService.finishOrder(orderId, new OrderReport(OrderResult.COMPLETED, null, null))
				.nextOrder()
				.orElse(null);
		}
		assertThat(taskService.get(task.getId()).getStatus()).isEqualTo(TaskStatus.COMPLETED);
		return task.getId();
	}

	private void inspect(String orderId, String boltId, RobotVerdict verdict) {
		TorqueMark mark = verdict == RobotVerdict.OK ? TorqueMark.ALIGNED : TorqueMark.MISALIGNED;
		taskService.recordInspection(orderId, new InspectionReport(boltId, mark, verdict, null));
	}

	private long reviewed(long taskId, boolean passed) {
		taskService.review(taskId, passed, null, TestLogin.adminId(jdbc));
		return taskId;
	}

	/** 시작하지 않고 종료한 작업 */
	private long aborted() {
		return aborted(equipment(), null);
	}

	/** 시작하지 않고 종료한 작업 */
	private long aborted(String equipmentId, Long anomalyEventId) {
		long id = track(taskService.create(equipmentId, anomalyEventId)).getId();
		new TransactionTemplate(transactionManager)
			.executeWithoutResult(status -> entityManager.find(Task.class, id).abort(Instant.now()));
		return id;
	}

	/** 운영자 조작 기록. 로봇 응답까지 끝난 것으로 남긴다 */
	private void operatorAction(long taskId, String action, String source) {
		jdbc.update("""
				INSERT INTO operator_action (task_id, action, source, result, requested_at, responded_at)
				VALUES (?, ?, ?, 'ACCEPTED', now(), now())""", taskId, action, source);
	}

	private int fastenSeq(long taskId) {
		return taskService.get(taskId)
			.getSteps()
			.stream()
			.filter(step -> step.getStep() == StepType.FASTEN)
			.mapToInt(TaskStep::getSeq)
			.findFirst()
			.orElseThrow();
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

	// --- 내려받기 ---

	/** 이 테스트가 시작한 때부터 지금까지 (오프셋 있는 시각) */
	private HttpResponse<byte[]> download(String path) throws Exception {
		return http.send(HttpRequest.newBuilder(uri(path + range())).GET().build(),
				HttpResponse.BodyHandlers.ofByteArray());
	}

	private JsonNode summary() throws Exception {
		HttpResponse<String> response = send("GET", "/api/metrics/summary" + range(), null);
		assertThat(response.statusCode()).as(response.body()).isEqualTo(200);
		return JSON.readTree(response.body());
	}

	private String range() {
		return "?from=" + encode(testStart.atZone(KST).toOffsetDateTime().toString()) + "&to="
				+ encode(Instant.now().plusSeconds(1).atZone(KST).toOffsetDateTime().toString());
	}

	private static Map<Long, Map<String, String>> byTask(HttpResponse<byte[]> response) {
		Map<Long, Map<String, String>> rows = new LinkedHashMap<>();
		records(response).forEach(row -> rows.put(Long.parseLong(row.get("작업 ID")), row));
		return rows;
	}

	/** CSV 행을 머리글 이름 → 값으로 */
	private static List<Map<String, String>> records(HttpResponse<byte[]> response) {
		assertThat(response.statusCode()).isEqualTo(200);
		String csv = new String(response.body(), StandardCharsets.UTF_8);
		assertThat(csv).startsWith("﻿").endsWith("\r\n");
		List<List<String>> rows = parse(csv.substring(1));
		List<String> header = rows.get(0);
		List<Map<String, String>> records = new ArrayList<>();
		for (List<String> row : rows.subList(1, rows.size())) {
			assertThat(row).as("칸 수").hasSameSizeAs(header);
			Map<String, String> record = new LinkedHashMap<>();
			for (int i = 0; i < header.size(); i++) {
				record.put(header.get(i), row.get(i));
			}
			records.add(record);
		}
		return records;
	}

	/** RFC 4180. 따옴표로 감싼 칸 안의 쉼표·두 번 쓴 따옴표를 푼다 */
	private static List<List<String>> parse(String csv) {
		List<List<String>> rows = new ArrayList<>();
		List<String> row = new ArrayList<>();
		StringBuilder cell = new StringBuilder();
		boolean quoted = false;
		for (int i = 0; i < csv.length(); i++) {
			char c = csv.charAt(i);
			if (quoted) {
				if (c == '"' && i + 1 < csv.length() && csv.charAt(i + 1) == '"') {
					cell.append('"');
					i++;
				}
				else if (c == '"') {
					quoted = false;
				}
				else {
					cell.append(c);
				}
			}
			else if (c == '"') {
				quoted = true;
			}
			else if (c == ',') {
				row.add(cell.toString());
				cell.setLength(0);
			}
			else if (c == '\n') {
				row.add(cell.toString());
				cell.setLength(0);
				rows.add(row);
				row = new ArrayList<>();
			}
			else if (c != '\r') {
				cell.append(c);
			}
		}
		return rows;
	}

	private static void assertRow(Map<String, String> row, String verdict, String reason) {
		assertThat(row).as("작업 %s", row.get("작업 ID")).containsEntry("판정", verdict).containsEntry("판정 이유", reason);
	}

	// --- HTTP ---

	private HttpResponse<String> send(String method, String path, String json) throws Exception {
		HttpRequest.Builder request = HttpRequest.newBuilder(uri(path)).header(TestLogin.CSRF_HEADER, TestLogin.csrf(http));
		if (json != null) {
			request.header("Content-Type", "application/json");
		}
		request.method(method,
				json == null ? HttpRequest.BodyPublishers.noBody() : HttpRequest.BodyPublishers.ofString(json));
		return http.send(request.build(), HttpResponse.BodyHandlers.ofString());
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

	private URI uri(String path) {
		return URI.create("http://localhost:" + port + path);
	}

	private static String encode(String value) {
		return URLEncoder.encode(value, StandardCharsets.UTF_8);
	}

	private String equipment() {
		return TestEquipment.registerNew(jdbc);
	}

}
