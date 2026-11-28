package com.a201.backend.robot;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.awaitility.Awaitility.await;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.sql.Timestamp;
import java.time.Duration;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;

import com.a201.backend.TestLogin;
import com.a201.backend.task.InspectionReport;
import com.a201.backend.task.OrderReport;
import com.a201.backend.task.OrderResult;
import com.a201.backend.task.RobotOrder;
import com.a201.backend.task.RobotVerdict;
import com.a201.backend.task.StepOutcome;
import com.a201.backend.task.StepReport;
import com.a201.backend.task.StepType;
import com.a201.backend.task.Task;
import com.a201.backend.task.TaskAlreadyRecordedException;
import com.a201.backend.task.TaskConflictException;
import com.a201.backend.task.TorqueMark;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 관제 실시간 연결 /ws/control (API 10장). 테스트 케이스 1~17, MR 리뷰 재현 1건,
 * 결과 확인·점검 처리 뒤 task.updated 2건.
 * 서버는 실제 EMQX 에 붙고, {@link FakeRobot} 이 로봇, {@link ControlClient} 가 관제 화면 노릇을 한다.
 */
class ControlSocketTests extends RobotMqttTestBase {

	/** 오지 않아야 하는 메시지를 기다리는 시간 */
	private static final Duration QUIET = Duration.ofMillis(500);

	/** com.a201.backend.control.RobotRelay 의 telemetry 간격 (100ms) */
	private static final Duration RELAY_INTERVAL = Duration.ofMillis(100);

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private HttpClient http;

	private final List<ControlClient> clients = new ArrayList<>();

	@Value("${local.server.port}")
	int port;

	@BeforeEach
	void login() throws Exception {
		http = TestLogin.loggedIn(port);
	}

	@Autowired
	RobotLink robotLink;

	@Autowired
	RobotTelemetryLink telemetryLink;

	@AfterEach
	void closeClients() {
		clients.forEach(ControlClient::close);
	}

	// 1
	@Test
	void helloIsFirstMessage() throws Exception {
		ControlClient client = open(null);

		JsonNode first = client.first();

		assertThat(first.get("type").asString()).isEqualTo("hello");
		assertThat(first.get("v").asInt()).isEqualTo(1);
		assertThat(first.get("ts").asString()).endsWith("+09:00");
		assertThat(first.get("payload").get("server_time").asString()).endsWith("+09:00");
	}

	// 2
	@Test
	void remainingScreenKeepsReceivingAfterAnotherCloses() throws Exception {
		ControlClient closing = connect();
		ControlClient staying = connect();
		closing.close();
		await().atMost(WAIT).until(() -> !closing.isOpen());

		Task task = taskService.create(EQUIPMENT, null);
		taskService.start(task.getId());

		assertThat(staying.next("task.updated").get("payload").get("status").asString()).isEqualTo("PENDING");
		assertThat(staying.next("task.updated").get("payload").get("status").asString()).isEqualTo("RUNNING");
	}

	@Test
	void notLoggedInIsUnauthorized() {
		// 로그인하지 않은 연결 요청은 Spring Security 가 401 로 막는다 (API 10.1)
		assertThatThrownBy(() -> ControlClient.connect(port, null, null)).hasStackTraceContaining("401");
	}

	// 3
	@Test
	void otherOriginIsRejected() throws Exception {
		// 핸드셰이크가 403 으로 거절된다 (Tomcat 클라이언트가 응답 코드를 메시지에 넣는다)
		assertThatThrownBy(() -> open("http://evil.example")).hasStackTraceContaining("403");

		// 같은 출처는 받는다. 거절한 이유가 출처라는 것을 확인한다
		assertThat(open("http://localhost:" + port).first().get("type").asString()).isEqualTo("hello");
	}

	// 4
	@Test
	void robotStatusIsSameAsStatusApi() throws Exception {
		Task task = startTask(EQUIPMENT);
		String order = "ord-" + task.getId() + "-1";
		ControlClient client = connect();
		sendConnection("ONLINE");

		awaitState(robot.state(FakeRobot.fields("mode", "AUTO", "orderId", order, "orderState", "RUNNING",
				"rejectedOrder", null, "stepSeq", 1, "stepAction", "NAVIGATE", "pose",
				FakeRobot.fields("x", 1.25, "y", -0.40, "theta", 1.571), "bitId", null, "battery",
				List.of(FakeRobot.fields("pack", "base", "percent", 76)), "errors", List.of())));

		JsonNode payload = client.next("robot.status").get("payload");
		assertThat(payload).isEqualTo(get("/api/robots/" + ROBOT));
		assertThat(payload.get("task_id").asLong()).isEqualTo(task.getId());
	}

	// 5
	@Test
	void unknownRobotStateIsNotSent() throws Exception {
		ControlClient client = connect();

		robot.raw("mm/v1/mm-99/state", """
				{ "schemaVersion": "1.0", "ts": 1, "robotId": "mm-99", "mode": "IDLE" }""");

		client.assertNone("robot.status", QUIET);
	}

	// 6
	@Test
	void onlineIsSentAsConnectedLink() throws Exception {
		ControlClient client = connect();

		sendConnection("ONLINE");

		JsonNode payload = client.next("robot.link").get("payload");
		assertThat(payload.get("robot_id").asString()).isEqualTo(ROBOT);
		assertThat(payload.get("connected").asBoolean()).isTrue();
		assertThat(payload.get("last_seen_at").asString()).endsWith("+09:00");
	}

	// 7
	@Test
	void brokenConnectionIsSentAsDisconnectedLink() throws Exception {
		ControlClient client = connect();
		sendConnection("ONLINE");
		client.next("robot.link");

		sendConnection("CONNECTIONBROKEN");

		assertThat(client.next("robot.link").get("payload").get("connected").asBoolean()).isFalse();
	}

	// 8
	@Test
	void retainedSameConnectionIsNotSentAgain() throws Exception {
		ControlClient client = connect();
		sendConnection("ONLINE");
		client.next("robot.link");
		sendState("AUTO", null, null);
		client.next("robot.status");

		// 서버가 다시 붙은 것처럼 다시 구독한다. retain 된 connection·state 를 다시 받는다
		robotLink.onConnected(true);

		client.next("robot.status");
		client.assertNone("robot.link", QUIET);
	}

	// 9
	@Test
	void telemetryIsSentAsReceived() throws Exception {
		ControlClient client = connectForTelemetry();

		JsonNode sent = robot.telemetry("base", FakeRobot.fields("pose",
				FakeRobot.fields("x", 1.25, "y", -0.40, "theta", 1.571), "velocity", FakeRobot.fields("v", 0.2, "w", 0.0)));

		JsonNode payload = client.next("robot.telemetry").get("payload");
		assertThat(payload.get("robot_id").asString()).isEqualTo(ROBOT);
		assertThat(payload.get("kind").asString()).isEqualTo("base");
		assertThat(payload.get("data")).isEqualTo(sent);
	}

	// 10
	@Test
	void telemetryIsSentAtMostOncePerKindIn100Millis() throws Exception {
		ControlClient client = connectForTelemetry();

		JsonNode firstBase = robot.telemetry("base", FakeRobot.fields("seq", 1));
		robot.telemetry("base", FakeRobot.fields("seq", 2));
		robot.telemetry("joints", FakeRobot.fields("seq", 3));

		List<JsonNode> sent = List.of(client.next("robot.telemetry").get("payload"),
				client.next("robot.telemetry").get("payload"));
		assertThat(sent).extracting(payload -> payload.get("kind").asString()).containsExactly("base", "joints");
		assertThat(sent.get(0).get("data")).isEqualTo(firstBase);
		client.assertNone("robot.telemetry", QUIET);

		clock.advance(RELAY_INTERVAL);
		JsonNode later = robot.telemetry("base", FakeRobot.fields("seq", 4));
		assertThat(client.next("robot.telemetry").get("payload").get("data")).isEqualTo(later);
	}

	// 11
	@Test
	void unknownKindAndBrokenTelemetryAreDroppedWithoutClosing() throws Exception {
		ControlClient client = connectForTelemetry();

		robot.raw("mm/v1/" + ROBOT + "/telemetry/foo", """
				{ "schemaVersion": "1.0", "ts": 1, "robotId": "mm-01" }""");
		robot.raw("mm/v1/" + ROBOT + "/telemetry/base", "{ broken");
		robot.telemetry("joints", FakeRobot.fields("seq", 1));

		assertThat(client.next("robot.telemetry").get("payload").get("kind").asString()).isEqualTo("joints");
		client.assertNone("robot.telemetry", QUIET);
	}

	// 12
	@Test
	void createdTaskIsSameAsListItem() throws Exception {
		ControlClient client = connect();

		Task task = taskService.create(EQUIPMENT, null);

		JsonNode payload = client.next("task.updated").get("payload");
		assertThat(payload.get("id").asLong()).isEqualTo(task.getId());
		assertThat(payload.get("status").asString()).isEqualTo("PENDING");
		assertThat(payload).isEqualTo(get("/api/tasks").get("items").get(0));
	}

	// 13
	@Test
	void startedTaskIsRunningAtNavigate() throws Exception {
		ControlClient client = connect();

		startTask(EQUIPMENT);

		client.next("task.updated");
		JsonNode payload = client.next("task.updated").get("payload");
		assertThat(payload.get("status").asString()).isEqualTo("RUNNING");
		assertThat(payload.get("current_step").asString()).isEqualTo("NAVIGATE");
	}

	// 14
	@Test
	void finishedStepMovesCurrentStep() throws Exception {
		Task task = startTask(EQUIPMENT);
		ControlClient client = connect();

		sendEvent("STEP_FINISHED", "ord-" + task.getId() + "-1", "stepSeq", 1, "action", "NAVIGATE", "result",
				"SUCCEEDED", "retries", 0, "startedAt", nowMillis(), "finishedAt", nowMillis());

		assertThat(client.next("task.updated").get("payload").get("current_step").asString()).isEqualTo("DOCK");
	}

	// 15
	@Test
	void noResponseHaltIsSent() throws Exception {
		startTask(EQUIPMENT);
		ControlClient client = connect();

		clock.advance(OrderResponseCheck.RESPONSE_TIMEOUT.plusSeconds(1));
		ticker.tick();

		JsonNode payload = client.next("task.updated").get("payload");
		assertThat(payload.get("status").asString()).isEqualTo("HALTED");
		assertThat(payload.get("halt_reason").asString()).isEqualTo("NO_RESPONSE");
	}

	// 끝 보고 누락 표시 (통신 규격 6.4)
	@Test
	void overdueOrderResultIsSentAsTaskUpdatedAndShownInListAndDetail() throws Exception {
		Task task = startTask(EQUIPMENT);
		String order = "ord-" + task.getId() + "-1";
		sendState("AUTO", order, "RUNNING");
		sendState("IDLE", order, "COMPLETED");
		await().atMost(WAIT)
			.until(() -> jdbc.queryForObject("SELECT finish_seen_at IS NOT NULL FROM task_order WHERE order_id = ?",
					Boolean.class, order));
		assertThat(get("/api/tasks/" + task.getId()).get("order_result_overdue").asBoolean()).isFalse();
		ControlClient client = connect();

		clock.advance(OrderResultCheck.RESULT_WAIT);
		ticker.tick();

		JsonNode payload = client.next("task.updated").get("payload");
		assertThat(payload.get("order_result_overdue").asBoolean()).isTrue();
		assertThat(payload.get("status").asString()).as("작업 상태는 그대로").isEqualTo("RUNNING");
		assertThat(payload).isEqualTo(get("/api/tasks").get("items").get(0));
		assertThat(get("/api/tasks/" + task.getId()).get("order_result_overdue").asBoolean()).isTrue();

		sendEvent("ORDER_FINISHED", order, "result", "COMPLETED", "eventCount", 0);

		assertThat(client.next("task.updated").get("payload").get("order_result_overdue").asBoolean())
			.as("끝 보고가 오면 꺼진다")
			.isFalse();
	}

	// 16
	@Test
	void conflictingCreateIsNotSent() throws Exception {
		ControlClient client = connect();
		taskService.create(EQUIPMENT, null);
		client.next("task.updated");

		assertThatThrownBy(() -> taskService.create(EQUIPMENT, null)).isInstanceOf(TaskConflictException.class);

		client.assertNone("task.updated", QUIET);
	}

	// 17
	@Test
	void ignoredReportIsNotSent() throws Exception {
		ControlClient client = connect();

		sendEvent("STEP_STARTED", "ord-999999-1", "stepSeq", 1, "action", "NAVIGATE", "startedAt", nowMillis());

		client.assertNone("task.updated", QUIET);
	}

	/** 멈춘 작업에 늦게 온 단계 보고는 기록만 하지만 진행 중인 단계(current_step)를 바꾸므로 보낸다 */
	@Test
	void recordedOnlyReportOnHaltedTaskIsSent() throws Exception {
		Task task = startTask(EQUIPMENT);
		clock.advance(OrderResponseCheck.RESPONSE_TIMEOUT.plusSeconds(1));
		ticker.tick();
		ControlClient client = connect();

		sendEvent("STEP_FINISHED", "ord-" + task.getId() + "-1", "stepSeq", 1, "action", "NAVIGATE", "result",
				"SUCCEEDED", "retries", 0, "startedAt", nowMillis(), "finishedAt", nowMillis());

		JsonNode payload = client.next("task.updated").get("payload");
		assertThat(payload.get("status").asString()).isEqualTo("HALTED");
		assertThat(payload.get("current_step").asString()).isEqualTo("DOCK");
	}

	/** 결과 확인을 남기면 보낸다. 이미 남겨 409 가 되면 보내지 않는다 */
	@Test
	void reviewIsSent() throws Exception {
		long id = finishedTask(Map.of(EQUIPMENT + "-b01", RobotVerdict.LOOSE_SUSPECTED, EQUIPMENT + "-b02",
				RobotVerdict.OK, EQUIPMENT + "-b03", RobotVerdict.OK))
			.getId();
		ControlClient client = connect();

		taskService.review(id, false, "마킹 어긋남", operator());

		JsonNode payload = client.next("task.updated").get("payload");
		assertThat(payload.get("status").asString()).isEqualTo("COMPLETED");
		assertThat(payload.get("review").get("passed").asBoolean()).isFalse();
		assertThat(payload).isEqualTo(get("/api/tasks").get("items").get(0));

		assertThatThrownBy(() -> taskService.review(id, true, null, operator())).isInstanceOf(TaskAlreadyRecordedException.class);
		client.assertNone("task.updated", QUIET);
	}

	/** 점검 요청을 처리하면 보낸다. 화면은 점검 요청 목록에서 뺀다 */
	@Test
	void resolvedInspectionIsSent() throws Exception {
		long id = finishedTask(Map.of()).getId();
		ControlClient client = connect();

		taskService.resolveInspection(id, "현장 확인", operator());

		JsonNode payload = client.next("task.updated").get("payload");
		assertThat(payload.get("status").asString()).isEqualTo("ESCALATED");
		assertThat(payload.get("inspection").get("open").asBoolean()).isFalse();
	}

	/**
	 * 진동 요약을 받으면 그 묶음을 진동 기록(6.5)과 같은 모양으로 같이 보낸다. 관제 그래프가 6.5 를 다시 읽지 않고
	 * 점을 이어 붙인다. 솎아서 저장하지 않은 정상 샘플도 싣는다 (API 10.2)
	 */
	@Test
	void vibrationIsSentWithReceivedSamples() throws Exception {
		ControlClient client = connect();
		OffsetDateTime t0 = OffsetDateTime.now(ZoneOffset.ofHours(9)).truncatedTo(ChronoUnit.MILLIS);

		uploadVibration(vibrationSample("S_A", t0, "NORMAL", 1.2), vibrationSample("S_B", t0, "WARNING", 3.4));

		JsonNode payload = client.next("equipment.vibration").get("payload");
		assertThat(payload.get("equipment_id").asString()).isEqualTo(EQUIPMENT);
		assertThat(payload.get("level").asString()).isEqualTo("WARNING");
		assertThat(OffsetDateTime.parse(payload.get("measured_at").asString()).toInstant()).isEqualTo(t0.toInstant());
		JsonNode sensorB = payload.get("samples").get(1);
		assertThat(sensorB.get("sensor_id").asString()).isEqualTo("S_B");
		assertThat(sensorB.get("level").asString()).isEqualTo("WARNING");
		assertThat(sensorB.get("features").get("anomaly_score").asDouble()).isEqualTo(3.4);
		assertThat(sensorB.get("features").get("threshold").asDouble()).isEqualTo(3.0);
		// 항목 모양은 진동 기록과 같다
		String at = t0.toString().replace("+", "%2B");
		assertThat(payload.get("samples"))
			.isEqualTo(get("/api/equipment/" + EQUIPMENT + "/vibration?from=" + at + "&to=" + at).get("samples"));

		// 5초 뒤의 정상 샘플은 저장하지 않지만(10초에 1개) 메시지에는 싣는다
		OffsetDateTime t1 = t0.plusSeconds(5);
		uploadVibration(vibrationSample("S_A", t1, "NORMAL", 1.1), vibrationSample("S_B", t1, "WARNING", 3.6));

		JsonNode later = client.next("equipment.vibration").get("payload").get("samples");
		assertThat(later.size()).isEqualTo(2);
		assertThat(later.get(0).get("sensor_id").asString()).isEqualTo("S_A");
		assertThat(OffsetDateTime.parse(later.get(0).get("measured_at").asString()).toInstant())
			.isEqualTo(t1.toInstant());
		assertThat(jdbc.queryForObject(
				"SELECT count(*) FROM vibration_sample WHERE equipment_id = ? AND sensor_id = 'S_A' AND measured_at >= ?",
				Integer.class, EQUIPMENT, Timestamp.from(t0.toInstant())))
			.isEqualTo(1);
	}

	/** 설비 게이트웨이가 진동 요약을 올린다 (API 6.4, 장치 키) */
	private void uploadVibration(String... samples) throws Exception {
		HttpResponse<String> response = TestLogin.client()
			.send(HttpRequest
				.newBuilder(URI.create("http://localhost:" + port + "/api/equipment/" + EQUIPMENT + "/vibration-samples"))
				.header("Authorization", "Bearer " + EQUIPMENT_KEY)
				.header("Content-Type", "application/json")
				.POST(HttpRequest.BodyPublishers.ofString("{\"samples\":[" + String.join(",", samples) + "]}"))
				.build(), HttpResponse.BodyHandlers.ofString());
		assertThat(response.statusCode()).as(response.body()).isEqualTo(202);
	}

	private static String vibrationSample(String sensorId, OffsetDateTime measuredAt, String level, double score) {
		return """
				{"sensor_id":"%s","measured_at":"%s","source":"MOCK","level":"%s",
				 "operating":{"shaft_rps":2.0,"direction":"+"},
				 "features":{"acc_rms_total":0.61,"anomaly_score":%s,"threshold":3.0,
				             "axis_share":{"x":0.8,"y":0.15,"z":0.05}}}
				""".formatted(sensorId, measuredAt, level, score);
	}

	/**
	 * 작업을 만들고 로봇 보고를 서비스에 바로 넣어 끝까지 진행한다 (TaskReviewApiTests 와 같은 방법). 모든 단계와 지시는 성공한다.
	 *
	 * @param inspected 점검 결과. 빠진 볼트는 결과가 없어 판정 불가가 된다. 정비 뒤 확인은 모두 OK
	 */
	private Task finishedTask(Map<String, RobotVerdict> inspected) {
		Task task = taskService.create(EQUIPMENT, null);
		RobotOrder order = taskService.start(task.getId());
		while (order != null) {
			String orderId = order.orderId();
			for (RobotOrder.Step step : order.steps()) {
				taskService.recordStepStarted(orderId, step.seq(), step.action(), clock.instant());
				taskService.recordStepFinished(orderId, new StepReport(step.seq(), step.action(),
						StepOutcome.SUCCEEDED, 0, null, null, clock.instant(), clock.instant(), null));
			}
			switch (order.orderType()) {
				case INSPECTION -> inspected.forEach(
						(boltId, verdict) -> taskService.recordInspection(orderId, inspection(boltId, verdict)));
				case MAINTENANCE -> order.steps()
					.stream()
					.filter(step -> step.action() == StepType.CHECK_BOLT)
					.flatMap(step -> ((List<?>) step.params().get("boltIds")).stream())
					.forEach(boltId -> taskService.recordInspection(orderId,
							inspection((String) boltId, RobotVerdict.OK)));
				case RETURN -> {
				}
			}
			order = taskService.finishOrder(orderId, new OrderReport(OrderResult.COMPLETED, null, null))
				.nextOrder()
				.orElse(null);
		}
		return taskService.get(task.getId());
	}

	private static InspectionReport inspection(String boltId, RobotVerdict verdict) {
		TorqueMark mark = verdict == RobotVerdict.OK ? TorqueMark.ALIGNED : TorqueMark.MISALIGNED;
		return new InspectionReport(boltId, mark, verdict, "/evidence/" + boltId + ".jpg");
	}

	/** 붙고 hello 를 받을 때까지 기다린다. hello 를 받았으면 그 뒤에 생긴 메시지는 모두 받는다 */
	private ControlClient connect() throws Exception {
		ControlClient client = open(null);
		client.next("hello");
		return client;
	}

	/**
	 * telemetry 테스트용. 구독이 끝나기를 기다리고(QoS 0 이라 그 전에 보낸 것은 사라진다),
	 * 앞 테스트가 보낸 telemetry 의 간격 제한에 걸리지 않게 시계를 넘긴다.
	 */
	private ControlClient connectForTelemetry() throws Exception {
		await().atMost(WAIT).until(telemetryLink::isSubscribed);
		clock.advance(Duration.ofSeconds(1));
		return connect();
	}

	private ControlClient open(String origin) throws Exception {
		ControlClient client = ControlClient.connect(port, origin, TestLogin.cookieHeader(http));
		clients.add(client);
		return client;
	}

	private JsonNode get(String path) throws Exception {
		HttpResponse<String> response = http.send(
				HttpRequest.newBuilder(URI.create("http://localhost:" + port + path)).GET().build(),
				HttpResponse.BodyHandlers.ofString());
		assertThat(response.statusCode()).isEqualTo(200);
		return JSON.readTree(response.body());
	}

}
