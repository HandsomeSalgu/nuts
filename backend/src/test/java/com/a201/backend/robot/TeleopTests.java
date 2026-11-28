package com.a201.backend.robot;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;

import com.a201.backend.TestLogin;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 원격 조작 서버 경로 (API 8.6·10.4, 원격 조작 규격 v0.7).
 * 서버는 실제 EMQX 에 붙고, {@link FakeRobot} 이 로봇, {@link ControlClient} 가 원격 조작 화면(/ws/teleop) 노릇을 한다.
 * 로봇 답을 기다리는 시간은 1초로 줄여 둔다.
 */
class TeleopTests extends RobotMqttTestBase {

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private static final Duration SHORT = Duration.ofSeconds(1);

	/** 오지 않아야 하는 메시지를 기다리는 시간 */
	private static final Duration QUIET = Duration.ofMillis(500);

	private static final String TELEOP = "/api/robots/" + ROBOT + "/teleop";

	@Autowired
	TeleopSessions teleop;

	@Autowired
	RobotTelemetryLink telemetryLink;

	@Value("${local.server.port}")
	int port;

	private HttpClient http;

	private final List<ControlClient> clients = new ArrayList<>();

	@BeforeEach
	void setUp() throws Exception {
		teleop.clear();
		teleop.timeouts(SHORT, SHORT, SHORT);
		http = TestLogin.loggedIn(port);
	}

	@AfterEach
	void tearDown() {
		clients.forEach(ControlClient::close);
		teleop.clear();
		teleop.timeouts(TeleopSessions.START_TIMEOUT, TeleopSessions.END_TIMEOUT, TeleopSessions.LOCATE_TIMEOUT);
	}

	// ---------------------------------------------------------------- 세션 시작·끝 (API 8.6)

	@Test
	void startSendsTeleopStartAndAnswers201WhenTheRobotAccepts() throws Exception {
		robotIdle();

		CompletableFuture<HttpResponse<String>> response = postAsync(TELEOP, "{\"session_id\":\"tp-a\"}");
		JsonNode sent = answerAction("teleopStart", "FINISHED", null, teleopState("tp-a"));

		assertThat(sent.get("schemaVersion").asString()).isEqualTo("1.1");
		assertThat(sent.get("actions").get(0).get("params").get("sessionId").asString()).isEqualTo("tp-a");
		HttpResponse<String> result = response.get(5, TimeUnit.SECONDS);
		assertThat(result.statusCode()).isEqualTo(201);
		assertThat(JSON.readTree(result.body()).get("session_id").asString()).isEqualTo("tp-a");
		assertThat(teleop.sessionOf(ROBOT)).hasValue("tp-a");
	}

	@Test
	void sameSessionAgainIsAcceptedWithoutAskingTheRobotAndAnotherSessionConflicts() throws Exception {
		robotIdle();
		openSession("tp-a");

		assertThat(post(TELEOP, "{\"session_id\":\"tp-a\"}").statusCode()).isEqualTo(201);
		assertThat(robot.nextInstantAction(QUIET)).as("같은 세션은 다시 보내지 않는다").isNull();
		assertError(post(TELEOP, "{\"session_id\":\"tp-b\"}"), 409, "TELEOP_ACTIVE");
	}

	@Test
	void robotRejectionIsReportedWithItsReason() throws Exception {
		robotIdle();

		CompletableFuture<HttpResponse<String>> response = postAsync(TELEOP, "{\"session_id\":\"tp-a\"}");
		answerAction("teleopStart", "FAILED", "ARM_POWER_FAILED", null);

		HttpResponse<String> result = response.get(5, TimeUnit.SECONDS);
		assertError(result, 409, "TELEOP_REJECTED");
		assertThat(JSON.readTree(result.body()).get("reason").asString()).isEqualTo("ARM_POWER_FAILED");
		assertThat(teleop.sessionOf(ROBOT)).as("거절된 세션은 남기지 않는다").isEmpty();
	}

	@Test
	void noAnswerIs504AndTheServerSendsTeleopEndToCleanUp() throws Exception {
		robotIdle();

		CompletableFuture<HttpResponse<String>> response = postAsync(TELEOP, "{\"session_id\":\"tp-a\"}");
		assertThat(robot.nextInstantAction(WAIT)).isNotNull();

		assertError(response.get(5, TimeUnit.SECONDS), 504, "ROBOT_NO_RESPONSE");
		FakeRobot.Received end = robot.nextInstantAction(WAIT);
		assertThat(end).isNotNull();
		assertThat(end.json().get("actions").get(0).get("actionType").asString()).isEqualTo("teleopEnd");
		assertThat(teleop.sessionOf(ROBOT)).isEmpty();
	}

	@Test
	void startIsRefusedWhenTheRobotIsOfflineBusyOrUnknownOrTheIdIsInvalid() throws Exception {
		assertError(post(TELEOP, "{\"session_id\":\"tp-a\"}"), 409, "ROBOT_OFFLINE");
		assertError(post("/api/robots/nope/teleop", "{\"session_id\":\"tp-a\"}"), 404, "ROBOT_NOT_FOUND");

		robotIdle();
		assertError(post(TELEOP, "{\"session_id\":\"bad id!\"}"), 400, "INVALID_REQUEST");
		assertError(post(TELEOP, "{}"), 400, "INVALID_REQUEST");

		startTask(EQUIPMENT);
		assertError(post(TELEOP, "{\"session_id\":\"tp-a\"}"), 409, "ROBOT_BUSY");
		assertThat(robot.nextInstantAction(QUIET)).as("로봇에 아무것도 보내지 않는다").isNull();
	}

	@Test
	void endSendsTeleopEndAndIsNoContentEvenWithoutASession() throws Exception {
		assertThat(delete(TELEOP).statusCode()).isEqualTo(204);

		robotIdle();
		openSession("tp-a");
		CompletableFuture<HttpResponse<String>> response = deleteAsync(TELEOP);
		JsonNode sent = answerAction("teleopEnd", "FINISHED", null, null);

		assertThat(sent.get("actions").get(0).get("params").get("sessionId").asString()).isEqualTo("tp-a");
		assertThat(response.get(5, TimeUnit.SECONDS).statusCode()).isEqualTo(204);
		assertThat(teleop.sessionOf(ROBOT)).isEmpty();
	}

	@Test
	void sessionIsDroppedWhenTheRobotEndsItItself() throws Exception {
		robotIdle();
		openSession("tp-a");
		robot.state(stateFields("TELEOP", teleopState("tp-a"), List.of()));
		await().atMost(WAIT).until(() -> teleop.sessionOf(ROBOT).isPresent());

		// 명령이 끊겨 로봇이 세션을 끝냈다 (SESSION_TIMEOUT)
		robot.state(stateFields("IDLE", null, List.of()));

		await().atMost(WAIT).until(() -> teleop.sessionOf(ROBOT).isEmpty());
	}

	// ---------------------------------------------------------------- 명령 중계 /ws/teleop (API 10.4)

	@Test
	void commandIsRelayedWithSeqAndOnlyTheFieldsOfItsSpace() throws Exception {
		robotIdle();
		openSession("tp-a");
		ControlClient screen = connect();
		screen.next("hello");

		screen.send(command("tp-a", "\"space\":\"JOINT\",\"joint\":{\"shoulder_pan\":0.5},\"tcp\":{\"x\":1.0}"));

		JsonNode sent = robot.nextTeleop(WAIT).json();
		assertThat(sent.get("sessionId").asString()).isEqualTo("tp-a");
		assertThat(sent.get("seq").asLong()).isEqualTo(1);
		assertThat(sent.get("ts").asLong()).isEqualTo(clock.millis());
		assertThat(sent.get("space").asString()).isEqualTo("JOINT");
		assertThat(sent.get("joint").get("shoulder_pan").asDouble()).isEqualTo(0.5);
		assertThat(sent.get("joint").get("wrist_flex").asDouble()).isZero();
		assertThat(sent.has("tcp")).as("space 에 맞지 않는 칸은 보내지 않는다").isFalse();
		assertThat(sent.get("spindle").asInt()).isZero();
	}

	@Test
	void commandsFasterThan50HzAreDroppedAndSeqKeepsCounting() throws Exception {
		robotIdle();
		openSession("tp-a");
		ControlClient screen = connect();
		screen.next("hello");

		screen.send(command("tp-a", "\"space\":\"TCP\",\"tcp\":{\"x\":1.0}"));
		assertThat(robot.nextTeleop(WAIT).json().get("seq").asLong()).isEqualTo(1);
		screen.send(command("tp-a", "\"space\":\"TCP\",\"tcp\":{\"x\":1.0}"));
		assertThat(robot.nextTeleop(QUIET)).as("15ms 안에 다시 온 명령").isNull();

		clock.advance(Duration.ofMillis(50));
		screen.send(command("tp-a", "\"space\":\"POINT\",\"point\":{\"x\":0.18,\"y\":0.02,\"z\":0.0},\"speed\":0.3"));
		JsonNode point = robot.nextTeleop(WAIT).json();
		assertThat(point.get("seq").asLong()).isEqualTo(2);
		assertThat(point.get("point").get("x").asDouble()).isEqualTo(0.18);
		assertThat(point.get("speed").asDouble()).isEqualTo(0.3);
	}

	@Test
	void invalidCommandsAndOtherSessionsAreDropped() throws Exception {
		robotIdle();
		openSession("tp-a");
		ControlClient screen = connect();
		screen.next("hello");

		screen.send(command("tp-x", "\"space\":\"JOINT\",\"joint\":{\"shoulder_pan\":0.5}"));
		clock.advance(Duration.ofMillis(50));
		screen.send(command("tp-a", "\"space\":\"JOINT\",\"joint\":{\"shoulder_pan\":1.5}"));
		clock.advance(Duration.ofMillis(50));
		screen.send(command("tp-a", "\"space\":\"BASE\""));
		clock.advance(Duration.ofMillis(50));
		screen.send("{\"v\":1,\"type\":\"teleop.command\",\"payload\":\"no\"}");
		screen.send("not json");

		assertThat(robot.nextTeleop(QUIET)).isNull();
	}

	@Test
	void closingTheBoundScreenEndsTheSession() throws Exception {
		robotIdle();
		openSession("tp-a");
		ControlClient screen = connect();
		screen.next("hello");
		screen.send(command("tp-a", "\"space\":\"JOINT\""));
		assertThat(robot.nextTeleop(WAIT)).isNotNull();

		screen.close();

		FakeRobot.Received end = robot.nextInstantAction(WAIT);
		assertThat(end).isNotNull();
		JsonNode action = end.json().get("actions").get(0);
		assertThat(action.get("actionType").asString()).isEqualTo("teleopEnd");
		assertThat(action.get("params").get("sessionId").asString()).isEqualTo("tp-a");
		await().atMost(WAIT).until(() -> teleop.sessionOf(ROBOT).isEmpty());
	}

	@Test
	void anotherScreenCannotCommandABoundSession() throws Exception {
		robotIdle();
		openSession("tp-a");
		ControlClient first = connect();
		first.next("hello");
		first.send(command("tp-a", "\"space\":\"JOINT\""));
		assertThat(robot.nextTeleop(WAIT)).isNotNull();
		ControlClient second = connect();
		second.next("hello");

		clock.advance(Duration.ofMillis(50));
		second.send(command("tp-a", "\"space\":\"JOINT\""));

		assertThat(robot.nextTeleop(QUIET)).isNull();
	}

	@Test
	void screenWithoutRobotIdIsClosed() throws Exception {
		ControlClient screen = ControlClient.connect(port, "/ws/teleop", null, TestLogin.cookieHeader(http));
		clients.add(screen);

		await().atMost(WAIT).until(() -> !screen.isOpen());
	}

	@Test
	void stateAimAndJointsAreRelayedToTheScreenInSnakeCase() throws Exception {
		await().atMost(WAIT).until(telemetryLink::isSubscribed);
		robotIdle();
		ControlClient screen = connect();
		screen.next("hello");

		robot.state(stateFields("TELEOP", teleopState("tp-a"), List.of()));
		JsonNode state = screen.next("teleop.state").get("payload");
		while (state.get("teleop").isNull()) {
			// 연결하자마자 받은 IDLE state 일 수 있다
			state = screen.next("teleop.state").get("payload");
		}
		assertThat(state.get("robot_id").asString()).isEqualTo(ROBOT);
		assertThat(state.get("mode").asString()).isEqualTo("TELEOP");
		assertThat(state.get("teleop").get("session_id").asString()).isEqualTo("tp-a");
		assertThat(state.get("teleop").get("last_seq").asLong()).isZero();
		assertThat(state.get("teleop").get("armed").asBoolean()).isFalse();

		robot.telemetry("teleop/aim", FakeRobot.fields("width", 640, "height", 480, "axisU", List.of(320.5, 321.0),
				"axisV", List.of(250.2, 251.0), "hit", FakeRobot.fields("u", 322.4, "v", 255.0, "distance", 0.042)));
		JsonNode aim = screen.next("teleop.aim").get("payload");
		assertThat(aim.get("axis_u").get(0).asDouble()).isEqualTo(320.5);
		assertThat(aim.get("hit").get("distance").asDouble()).isEqualTo(0.042);

		robot.telemetry("joints", FakeRobot.fields("names", List.of("shoulder_pan"), "positions", List.of(0.012),
				"velocities", List.of(0.0)));
		JsonNode joints = screen.next("teleop.joints").get("payload");
		assertThat(joints.get("names").get(0).asString()).isEqualTo("shoulder_pan");
		assertThat(joints.get("positions").get(0).asDouble()).isEqualTo(0.012);
	}

	// ---------------------------------------------------------------- 터치 위치 (API 8.6, 규격 4.6)

	@Test
	void locateAsksTheRobotAndReturnsItsAnswer() throws Exception {
		await().atMost(WAIT).until(telemetryLink::isSubscribed);
		robotIdle();

		CompletableFuture<HttpResponse<String>> response = postAsync(TELEOP + "/locate", "{\"u\":320.0,\"v\":240.0}");
		JsonNode request = robot.nextLocate(WAIT).json();
		assertThat(request.get("u").asDouble()).isEqualTo(320.0);
		assertThat(request.get("v").asDouble()).isEqualTo(240.0);
		robot.telemetry("teleop/locate", FakeRobot.fields("requestId", "other", "ok", false));
		robot.telemetry("teleop/locate",
				FakeRobot.fields("requestId", request.get("requestId").asString(), "ok", true, "reason", "", "point",
						FakeRobot.fields("x", 0.182, "y", 0.021, "z", 0.004), "distance", 0.231, "reachable", false,
						"unreachable", "TCP_MIN_Z", "goal", null));

		HttpResponse<String> result = response.get(5, TimeUnit.SECONDS);
		assertThat(result.statusCode()).isEqualTo(200);
		JsonNode body = JSON.readTree(result.body());
		assertThat(body.get("ok").asBoolean()).isTrue();
		assertThat(body.get("point").get("x").asDouble()).isEqualTo(0.182);
		assertThat(body.get("distance").asDouble()).isEqualTo(0.231);
		assertThat(body.get("reachable").asBoolean()).isFalse();
		assertThat(body.get("unreachable").asString()).isEqualTo("TCP_MIN_Z");
		assertThat(body.get("goal").isNull()).isTrue();
	}

	@Test
	void locateWithoutAnswerOrRobotOrValuesFails() throws Exception {
		assertError(post(TELEOP + "/locate", "{\"u\":1,\"v\":2}"), 409, "ROBOT_OFFLINE");

		robotIdle();
		assertError(post(TELEOP + "/locate", "{\"u\":1}"), 400, "INVALID_REQUEST");
		assertError(post(TELEOP + "/locate", "{\"u\":1,\"v\":2}"), 504, "ROBOT_NO_RESPONSE");
	}

	// ---------------------------------------------------------------- 도움

	private void robotIdle() {
		sendConnection("ONLINE");
		sendState("IDLE", null, null);
	}

	/** 세션을 연다. 로봇이 받아들이고 state 에 그 세션을 싣는다 */
	private void openSession(String sessionId) throws Exception {
		CompletableFuture<HttpResponse<String>> response = postAsync(TELEOP, "{\"session_id\":\"" + sessionId + "\"}");
		answerAction("teleopStart", "FINISHED", null, teleopState(sessionId));
		assertThat(response.get(5, TimeUnit.SECONDS).statusCode()).isEqualTo(201);
	}

	/**
	 * 서버가 보낸 즉시 명령을 받아 그 결과를 state 의 actionStates 로 알린다.
	 *
	 * @param teleop 원격 조작 상태. null 이면 IDLE
	 * @return 서버가 보낸 즉시 명령
	 */
	private JsonNode answerAction(String actionType, String status, String reason, Map<String, Object> teleop)
			throws InterruptedException {
		FakeRobot.Received received = robot.nextInstantAction(WAIT);
		assertThat(received).as(actionType + " 를 받지 못했다").isNotNull();
		JsonNode action = received.json().get("actions").get(0);
		assertThat(action.get("actionType").asString()).isEqualTo(actionType);
		robot.state(stateFields(teleop == null ? "IDLE" : "TELEOP", teleop,
				List.of(FakeRobot.action(action.get("actionId").asString(), actionType, status, reason))));
		return received.json();
	}

	private static Map<String, Object> stateFields(String mode, Map<String, Object> teleop,
			List<Map<String, Object>> actionStates) {
		return FakeRobot.fields("mode", mode, "orderId", null, "orderState", null, "rejectedOrder", null, "stepSeq",
				null, "stepAction", null, "bitId", null, "errors", List.of(), "actionStates", actionStates, "teleop",
				teleop);
	}

	private static Map<String, Object> teleopState(String sessionId) {
		return FakeRobot.fields("sessionId", sessionId, "lastSeq", 0, "holding", false, "armed", false, "limited",
				List.of(), "reached", false);
	}

	private static String command(String sessionId, String fields) {
		return "{\"v\":1,\"type\":\"teleop.command\",\"payload\":{\"session_id\":\"" + sessionId + "\"," + fields + "}}";
	}

	private ControlClient connect() throws Exception {
		ControlClient client = ControlClient.connect(port, "/ws/teleop?robot_id=" + ROBOT, null,
				TestLogin.cookieHeader(http));
		clients.add(client);
		return client;
	}

	private void assertError(HttpResponse<String> response, int status, String code) {
		assertThat(response.statusCode()).as(response.body()).isEqualTo(status);
		assertThat(JSON.readTree(response.body()).get("code").asString()).isEqualTo(code);
	}

	private HttpRequest.Builder request(String path) {
		return HttpRequest.newBuilder(URI.create("http://localhost:" + port + path))
			.header("Content-Type", "application/json")
			.header(TestLogin.CSRF_HEADER, TestLogin.csrf(http));
	}

	private HttpResponse<String> post(String path, String body) throws Exception {
		return http.send(request(path).POST(HttpRequest.BodyPublishers.ofString(body)).build(),
				HttpResponse.BodyHandlers.ofString());
	}

	private CompletableFuture<HttpResponse<String>> postAsync(String path, String body) {
		return http.sendAsync(request(path).POST(HttpRequest.BodyPublishers.ofString(body)).build(),
				HttpResponse.BodyHandlers.ofString());
	}

	private HttpResponse<String> delete(String path) throws Exception {
		return http.send(request(path).DELETE().build(), HttpResponse.BodyHandlers.ofString());
	}

	private CompletableFuture<HttpResponse<String>> deleteAsync(String path) {
		return http.sendAsync(request(path).DELETE().build(), HttpResponse.BodyHandlers.ofString());
	}

}
