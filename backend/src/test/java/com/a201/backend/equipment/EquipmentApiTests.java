package com.a201.backend.equipment;

import static org.assertj.core.api.Assertions.assertThat;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.time.temporal.ChronoUnit;
import java.util.HexFormat;
import java.util.UUID;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

import com.a201.backend.TestLogin;
import com.a201.backend.TestcontainersConfiguration;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 설비·진동·이상 이벤트 API (6.1~6.5, 7.1, 7.2)와 장치 키 (9.2). #100, -102.
 * 테스트마다 다른 설비를 써서 실행 순서와 상관없게 한다. 장치 키는 설비마다 하나다.
 */
@Import(TestcontainersConfiguration.class)
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT)
class EquipmentApiTests {

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private static final ZoneOffset KST = ZoneOffset.ofHours(9);

	/** 진동 요약 */
	private static final String VIB = "eq-test-vib";

	/** 이상 이벤트 */
	private static final String ANOMALY = "eq-test-anomaly";

	/** 끈 설비 */
	private static final String INACTIVE = "eq-test-off";

	/** 키는 있지만 등록하지 않은 설비 */
	private static final String UNREGISTERED = "eq-test-none";

	@DynamicPropertySource
	static void deviceKeys(DynamicPropertyRegistry registry) {
		registry.add("a201.device-keys.equipment-keys", () -> String.join(",", VIB + ":" + sha256(key(VIB)),
				ANOMALY + ":" + sha256(key(ANOMALY)), INACTIVE + ":" + sha256(key(INACTIVE)),
				UNREGISTERED + ":" + sha256(key(UNREGISTERED))));
	}

	@Value("${local.server.port}")
	int port;

	@Autowired
	JdbcTemplate jdbc;

	private HttpClient admin;

	@BeforeEach
	void setUp() throws Exception {
		admin = TestLogin.loggedIn(port);
		for (String id : new String[] { VIB, ANOMALY, INACTIVE }) {
			if (send(admin, "GET", "/api/equipment/" + id, null, null).statusCode() == 404) {
				assertThat(send(admin, "POST", "/api/equipment", "{\"id\":\"" + id + "\",\"name\":\"시험 설비\"}", null)
					.statusCode()).isEqualTo(201);
			}
		}
	}

	// ---------------------------------------------------------------- 6.1~6.3 설비 관리

	@Test
	void adminRegistersAndEditsEquipment() throws Exception {
		String id = "eq-manage-" + UUID.randomUUID().toString().substring(0, 8);

		HttpResponse<String> created = send(admin, "POST", "/api/equipment",
				"{\"id\":\" " + id.toUpperCase() + " \",\"name\":\"리드 스크류 이송축\",\"location\":\"A 구역\"}", null);
		assertThat(created.statusCode()).as(created.body()).isEqualTo(201);
		JsonNode body = JSON.readTree(created.body());
		assertThat(body.get("id").asString()).isEqualTo(id);
		assertThat(body.get("active").asBoolean()).isTrue();
		assertThat(body.get("vibration").isNull()).isTrue();
		assertThat(body.get("open_task").isNull()).isTrue();
		assertThat(body.get("targets").size()).isZero();

		assertProblem(send(admin, "POST", "/api/equipment", "{\"id\":\"" + id + "\",\"name\":\"x\"}", null), 409,
				"EQUIPMENT_ID_TAKEN");

		HttpResponse<String> patched = send(admin, "PATCH", "/api/equipment/" + id,
				"{\"name\":\"이송축\",\"location\":\"\"}", null);
		assertThat(patched.statusCode()).as(patched.body()).isEqualTo(200);
		assertThat(JSON.readTree(patched.body()).get("name").asString()).isEqualTo("이송축");
		assertThat(JSON.readTree(patched.body()).get("location").isNull()).isTrue();

		HttpResponse<String> targets = send(admin, "PUT", "/api/equipment/" + id + "/targets", """
				{"targets":[{"target_id":"bolt-2","target_type":"BOLT","description":"필로우 블록 볼트"},
				            {"target_id":"Bolt-1","target_type":"BOLT","description":"모터 브래킷 볼트"}]}
				""", null);
		assertThat(targets.statusCode()).as(targets.body()).isEqualTo(200);
		JsonNode list = JSON.readTree(targets.body()).get("targets");
		assertThat(list.size()).isEqualTo(2);
		assertThat(list.get(0).get("target_id").asString()).isEqualTo("bolt-1");

		// 통째로 바꾼다: 빠진 부위는 지운다
		HttpResponse<String> replaced = send(admin, "PUT", "/api/equipment/" + id + "/targets",
				"{\"targets\":[{\"target_id\":\"bolt-1\",\"target_type\":\"NUT\"}]}", null);
		assertThat(JSON.readTree(replaced.body()).get("targets").size()).isEqualTo(1);
		assertThat(JSON.readTree(replaced.body()).get("targets").get(0).get("target_type").asString()).isEqualTo("NUT");

		assertProblem(send(admin, "PUT", "/api/equipment/" + id + "/targets",
				"{\"targets\":[{\"target_id\":\"b\",\"target_type\":\"BOLT\"},{\"target_id\":\"B\",\"target_type\":\"BOLT\"}]}",
				null), 400, "INVALID_REQUEST");
		assertProblem(send(admin, "PUT", "/api/equipment/" + id + "/targets",
				"{\"targets\":[{\"target_id\":\"b\",\"target_type\":\"SCREW\"}]}", null), 400, "INVALID_REQUEST");

		HttpResponse<String> all = send(admin, "GET", "/api/equipment", null, null);
		assertThat(all.statusCode()).isEqualTo(200);
		assertThat(all.body()).contains("\"id\":\"" + id + "\"").doesNotContain("\"targets\"");

		assertProblem(send(admin, "GET", "/api/equipment/eq-nothing-here", null, null), 404, "EQUIPMENT_NOT_FOUND");
		assertProblem(send(admin, "GET", "/api/equipment/eq%2101", null, null), 400, "INVALID_EQUIPMENT_ID");
	}

	@Test
	void operatorReadsButCannotManage() throws Exception {
		String username = "op-" + UUID.randomUUID().toString().substring(0, 8);
		assertThat(send(admin, "POST", "/api/users",
				"{\"gitlab_username\":\"" + username + "\",\"display_name\":\"운영자\",\"role\":\"OPERATOR\"}", null)
			.statusCode()).isEqualTo(201);
		HttpClient operator = TestLogin.loggedIn(port, username);

		assertThat(send(operator, "GET", "/api/equipment", null, null).statusCode()).isEqualTo(200);
		assertProblem(send(operator, "POST", "/api/equipment", "{\"id\":\"eq-x\",\"name\":\"x\"}", null), 403,
				"FORBIDDEN");
		assertProblem(send(operator, "PATCH", "/api/equipment/" + VIB, "{\"active\":false}", null), 403, "FORBIDDEN");
		assertProblem(send(TestLogin.client(), "GET", "/api/equipment", null, null), 401, "UNAUTHENTICATED");
	}

	// ---------------------------------------------------------------- 6.4 진동 요약, 9.2 장치 키

	@Test
	void deviceKeyIsRequiredAndBoundToEquipment() throws Exception {
		// 다른 테스트의 최신값·10초 솎기·그래프 범위에 걸리지 않는 센서와 시각
		String body = samples(sample("S_X", now().minusHours(3), "WARNING"));
		String path = "/api/equipment/" + VIB + "/vibration-samples";

		assertProblem(send(TestLogin.client(), "POST", path, body, null), 401, "UNAUTHENTICATED");
		assertProblem(send(TestLogin.client(), "POST", path, body, "wrong-key"), 401, "UNAUTHENTICATED");
		// 로그인한 운영자도 장치 키 없이는 올릴 수 없다
		assertProblem(send(admin, "POST", path, body, null), 403, "FORBIDDEN");
		// 다른 설비의 키
		assertProblem(send(TestLogin.client(), "POST", path, body, key(ANOMALY)), 403, "FORBIDDEN");
		assertThat(send(TestLogin.client(), "POST", path, body, key(VIB)).statusCode()).isEqualTo(202);
	}

	@Test
	void vibrationSamplesAreStoredThinnedAndShown() throws Exception {
		OffsetDateTime t0 = now().minusMinutes(5);
		String path = "/api/equipment/" + VIB + "/vibration-samples";

		HttpResponse<String> first = send(TestLogin.client(), "POST", path,
				samples(sample("S_A", t0, "NORMAL"), sample("S_B", t0, "WARNING")), key(VIB));
		assertThat(first.statusCode()).as(first.body()).isEqualTo(202);
		assertThat(JSON.readTree(first.body()).get("accepted").asInt()).isEqualTo(2);

		// 재전송은 받지만 저장하지 않는다
		assertThat(send(TestLogin.client(), "POST", path, samples(sample("S_A", t0, "NORMAL")), key(VIB)).statusCode())
			.isEqualTo(202);
		// 정상은 10초에 1개: 5초 뒤는 버리고 10초 뒤는 저장한다. 주의는 모두 저장한다
		send(TestLogin.client(), "POST", path,
				samples(sample("S_A", t0.plusSeconds(5), "NORMAL"), sample("S_B", t0.plusSeconds(5), "WARNING")),
				key(VIB));
		send(TestLogin.client(), "POST", path, samples(sample("S_A", t0.plusSeconds(10), "NORMAL")), key(VIB));

		assertThat(countSamples(VIB, "S_A")).isEqualTo(2);
		assertThat(countSamples(VIB, "S_B")).isEqualTo(2);

		// 최신값은 가장 늦은 묶음에서 가장 심한 단계
		JsonNode detail = JSON.readTree(send(admin, "GET", "/api/equipment/" + VIB, null, null).body());
		assertThat(detail.get("vibration").get("level").asString()).isEqualTo("NORMAL");
		assertThat(OffsetDateTime.parse(detail.get("vibration").get("measured_at").asString()).toInstant())
			.isEqualTo(t0.plusSeconds(10).toInstant());

		HttpResponse<String> history = send(admin, "GET", "/api/equipment/" + VIB + "/vibration?sensor_id=S_A",
				null, null);
		assertThat(history.statusCode()).as(history.body()).isEqualTo(200);
		JsonNode points = JSON.readTree(history.body()).get("samples");
		assertThat(points.size()).isEqualTo(2);
		assertThat(points.get(0).get("features").get("acc_rms_total").asDouble()).isEqualTo(0.44);
		// 그래프에 그리는 세 값만 준다 (에서 threshold 를 더함)
		assertThat(points.get(0).get("features").get("threshold").asDouble()).isEqualTo(3.0);
		assertThat(points.get(0).get("features").propertyNames()).containsExactlyInAnyOrder("acc_rms_total",
				"anomaly_score", "threshold");
		assertThat(points.get(0).get("operating").get("shaft_rps").asDouble()).isEqualTo(2.0);
		assertThat(points.get(0).get("measured_at").asString()).endsWith("+09:00");

		HttpResponse<String> thinned = send(admin, "GET", "/api/equipment/" + VIB + "/vibration?max_points=1", null,
				null);
		// 센서마다 1개
		assertThat(JSON.readTree(thinned.body()).get("samples").size()).isEqualTo(2);

		String from = t0.minusHours(2).toString().replace("+", "%2B");
		String to = t0.toString().replace("+", "%2B");
		assertProblem(send(admin, "GET", "/api/equipment/" + VIB + "/vibration?from=" + from + "&to=" + to, null, null),
				400, "INVALID_REQUEST");
		assertProblem(send(admin, "GET", "/api/equipment/" + VIB + "/vibration?from=" + to + "&to=" + from, null, null),
				400, "INVALID_REQUEST");
	}

	@Test
	void inactiveOrUnregisteredEquipmentIsRejected() throws Exception {
		assertThat(send(admin, "PATCH", "/api/equipment/" + INACTIVE, "{\"active\":false}", null).statusCode())
			.isEqualTo(200);

		assertProblem(send(TestLogin.client(), "POST", "/api/equipment/" + INACTIVE + "/vibration-samples",
				samples(sample("S_A", now(), "NORMAL")), key(INACTIVE)), 409, "EQUIPMENT_INACTIVE");
		assertProblem(send(TestLogin.client(), "POST", "/api/equipment/" + UNREGISTERED + "/vibration-samples",
				samples(sample("S_A", now(), "NORMAL")), key(UNREGISTERED)), 404, "EQUIPMENT_NOT_FOUND");
		assertProblem(send(TestLogin.client(), "POST", "/api/equipment/" + VIB + "/vibration-samples",
				"{\"samples\":[]}", key(VIB)), 400, "INVALID_REQUEST");
		assertProblem(send(TestLogin.client(), "POST", "/api/equipment/" + VIB + "/vibration-samples",
				samples(sample("S_A", now(), "NORMAL").replace("\"+\"", "\"x\"")), key(VIB)), 400, "INVALID_REQUEST");
	}

	// ---------------------------------------------------------------- 7.1, 7.2 이상 이벤트

	@Test
	void anomalyEventsCreateTaskOncePerAnomalyPeriod() throws Exception {
		OffsetDateTime t0 = now().minusMinutes(3);

		JsonNode warning = created(anomaly(UUID.randomUUID().toString(), ANOMALY, t0, "WARNING"), 201);
		assertThat(warning.get("disposition").asString()).isEqualTo("NO_TASK");
		assertThat(warning.get("task_id").isNull()).isTrue();

		String externalId = UUID.randomUUID().toString();
		JsonNode critical = created(anomaly(externalId, ANOMALY, t0.plusSeconds(10), "CRITICAL"), 201);
		assertThat(critical.get("disposition").asString()).isEqualTo("TASK_CREATED");
		long taskId = critical.get("task_id").asLong();
		assertThat(taskId).isPositive();

		// 재전송: 200 과 처음 결과
		JsonNode replay = created(anomaly(externalId, ANOMALY, t0.plusSeconds(10), "CRITICAL"), 200);
		assertThat(replay.get("id").asLong()).isEqualTo(critical.get("id").asLong());
		assertThat(replay.get("task_id").asLong()).isEqualTo(taskId);

		// 같은 이상 구간에서 다시 오면 출동하지 않는다
		JsonNode again = created(anomaly(UUID.randomUUID().toString(), ANOMALY, t0.plusSeconds(20), "CRITICAL"), 201);
		assertThat(again.get("disposition").asString()).isEqualTo("SUPPRESSED");

		// 모두 NORMAL 인 진동 요약이 오면 구간이 끝난다. 작업은 아직 끝나지 않아 다음은 EQUIPMENT_BUSY
		assertThat(send(TestLogin.client(), "POST", "/api/equipment/" + ANOMALY + "/vibration-samples",
				samples(sample("S_A", t0.plusSeconds(30), "NORMAL"), sample("S_B", t0.plusSeconds(30), "NORMAL")),
				key(ANOMALY)).statusCode()).isEqualTo(202);
		JsonNode busy = created(anomaly(UUID.randomUUID().toString(), ANOMALY, t0.plusSeconds(40), "CRITICAL"), 201);
		assertThat(busy.get("disposition").asString()).isEqualTo("EQUIPMENT_BUSY");

		JsonNode equipment = JSON.readTree(send(admin, "GET", "/api/equipment/" + ANOMALY, null, null).body());
		assertThat(equipment.get("open_task").get("id").asLong()).isEqualTo(taskId);

		HttpResponse<String> list = send(admin, "GET", "/api/anomaly-events?equipment_id=" + ANOMALY, null, null);
		assertThat(list.statusCode()).as(list.body()).isEqualTo(200);
		JsonNode items = JSON.readTree(list.body()).get("items");
		assertThat(items.size()).isEqualTo(4);
		// 감지 시각이 늦은 것부터
		assertThat(items.get(0).get("disposition").asString()).isEqualTo("EQUIPMENT_BUSY");
		assertThat(items.get(0).get("cleared_at").isNull()).isTrue();
		JsonNode taskCreated = items.get(2);
		assertThat(taskCreated.get("external_id").asString()).isEqualTo(externalId);
		assertThat(taskCreated.get("task_id").asLong()).isEqualTo(taskId);
		assertThat(taskCreated.get("detail").get("dominant_sensor").asString()).isEqualTo("S_A");
		assertThat(OffsetDateTime.parse(taskCreated.get("cleared_at").asString()).toInstant())
			.isEqualTo(t0.plusSeconds(30).toInstant());

		HttpResponse<String> task = send(admin, "GET", "/api/tasks/" + taskId, null, null);
		assertThat(task.body()).contains("\"equipment_id\":\"" + ANOMALY + "\"");
	}

	@Test
	void anomalyEventNeedsDeviceKeyOfThatEquipment() throws Exception {
		String body = anomaly(UUID.randomUUID().toString(), ANOMALY, now(), "WARNING");

		assertProblem(send(TestLogin.client(), "POST", "/api/anomaly-events", body, null), 401, "UNAUTHENTICATED");
		assertProblem(send(TestLogin.client(), "POST", "/api/anomaly-events", body, key(VIB)), 403, "FORBIDDEN");
		assertProblem(send(TestLogin.client(), "POST", "/api/anomaly-events",
				anomaly(UUID.randomUUID().toString(), UNREGISTERED, now(), "CRITICAL"), key(UNREGISTERED)), 404,
				"EQUIPMENT_NOT_FOUND");
		assertProblem(send(TestLogin.client(), "POST", "/api/anomaly-events",
				body.replace("\"WARNING\"", "\"BAD\""), key(ANOMALY)), 400, "INVALID_REQUEST");
	}

	// ---------------------------------------------------------------- 도우미

	private JsonNode created(String body, int status) throws Exception {
		HttpResponse<String> response = send(TestLogin.client(), "POST", "/api/anomaly-events", body, key(ANOMALY));
		assertThat(response.statusCode()).as(response.body()).isEqualTo(status);
		return JSON.readTree(response.body());
	}

	private int countSamples(String equipmentId, String sensorId) {
		return jdbc.queryForObject("SELECT count(*) FROM vibration_sample WHERE equipment_id = ? AND sensor_id = ?",
				Integer.class, equipmentId, sensorId);
	}

	private static OffsetDateTime now() {
		return OffsetDateTime.now(KST).truncatedTo(ChronoUnit.MILLIS);
	}

	private static String samples(String... samples) {
		return "{\"samples\":[" + String.join(",", samples) + "]}";
	}

	private static String sample(String sensorId, OffsetDateTime measuredAt, String level) {
		return """
				{"sensor_id":"%s","measured_at":"%s","source":"MOCK","level":"%s",
				 "operating":{"shaft_rps":2.0,"direction":"+"},
				 "features":{"acc_rms_total":0.44,"anomaly_score":1.31,"threshold":3.0,
				             "axis_share":{"x":0.8,"y":0.15,"z":0.05}}}
				""".formatted(sensorId, measuredAt, level);
	}

	private static String anomaly(String externalId, String equipmentId, OffsetDateTime detectedAt, String level) {
		return """
				{"external_id":"%s","equipment_id":"%s","detected_at":"%s","level":"%s","source":"MOCK",
				 "detail":{"anomaly_score":26.3,"threshold":3.0,"consecutive":3,"dominant_sensor":"S_A",
				           "change_ratio_ab":10.2,"baseline_id":"bl-1","operating":{"shaft_rps":2.0,"direction":"+"}}}
				""".formatted(externalId, equipmentId, detectedAt, level);
	}

	private static String key(String equipmentId) {
		return "test-device-key-" + equipmentId;
	}

	private static String sha256(String value) {
		try {
			return HexFormat.of()
				.formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8)));
		}
		catch (Exception e) {
			throw new IllegalStateException(e);
		}
	}

	private HttpResponse<String> send(HttpClient http, String method, String path, String json, String deviceKey)
			throws Exception {
		HttpRequest.Builder request = HttpRequest.newBuilder(URI.create("http://localhost:" + port + path));
		if (!method.equals("GET") && deviceKey == null) {
			request.header(TestLogin.CSRF_HEADER, TestLogin.csrf(http));
		}
		if (deviceKey != null) {
			request.header("Authorization", "Bearer " + deviceKey);
		}
		if (json != null) {
			request.header("Content-Type", "application/json");
		}
		request.method(method, json == null ? HttpRequest.BodyPublishers.noBody()
				: HttpRequest.BodyPublishers.ofString(json));
		return http.send(request.build(), HttpResponse.BodyHandlers.ofString());
	}

	private static JsonNode assertProblem(HttpResponse<String> response, int status, String code) throws Exception {
		assertThat(response.statusCode()).as(response.body()).isEqualTo(status);
		JsonNode body = JSON.readTree(response.body());
		assertThat(body.get("code").asString()).as(response.body()).isEqualTo(code);
		return body;
	}

}
