package com.a201.backend.robot;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Value;

import com.a201.backend.TestLogin;
import com.a201.backend.task.RobotView;
import com.a201.backend.task.Task;
import com.a201.backend.task.TaskStatus;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 로봇 연결·정지·고장 기록 (ERD 5.2 robot_event, API 8.3 2차, task-state.md 9장 3번).
 * 기록만 하고 작업 상태는 바꾸지 않는다.
 */
class RobotEventLogTests extends RobotMqttTestBase {

	private static final JsonMapper JSON = JsonMapper.builder().build();

	/** 2026-10-30T10:00:00+09:00 */
	private static final long TEN_O_CLOCK = Instant.parse("2026-10-30T01:00:00Z").toEpochMilli();

	private HttpClient http;

	@Value("${local.server.port}")
	int port;

	@BeforeEach
	void login() throws Exception {
		http = TestLogin.loggedIn(port);
	}

	@Test
	void connectionChangesAreRecordedOnce() {
		sendConnection("ONLINE");
		robot.connection("ONLINE");
		sendConnection("CONNECTIONBROKEN");

		await().atMost(WAIT).until(() -> rows().size() == 2);
		assertThat(rows()).extracting(row -> row.get("type") + ":" + row.get("detail"))
			.containsExactly("CONNECTED:ONLINE", "DISCONNECTED:CONNECTIONBROKEN");
		Map<String, Object> broken = rows().get(1);
		assertThat(broken.get("occurred_at")).as("Last Will 은 서버가 받은 시각").isEqualTo(broken.get("received_at"));

		// 서버가 다시 시작하면 retain 된 같은 값을 또 받는다. DB 의 마지막 기록과 같으면 남기지 않는다
		store.clear();
		sendConnection("CONNECTIONBROKEN");
		sendConnection("ONLINE");

		await().atMost(WAIT).until(() -> rows().size() == 3);
		assertThat(rows().get(2).get("type")).isEqualTo("CONNECTED");
	}

	@Test
	void stopAndFaultAreRecordedWithTaskInProgressWithoutChangingIt() {
		Task task = startTask(EQUIPMENT);
		String order = "ord-" + task.getId() + "-1";
		String stop = sendEvent("STOP_ENTERED", order, "source", "LOCAL", "ts", TEN_O_CLOCK);
		sendEvent("FAULT", null, "code", "GRIPPER_FAULT", "level", "FATAL", "detail", "그리퍼 응답 없음");
		// 다시 보낸 이벤트는 한 번만 남는다 (통신 규격 6.2)
		robot.event(stop, "STOP_ENTERED", order, "source", "LOCAL", "ts", TEN_O_CLOCK);
		sendEvent("STOP_CLEARED", null, "source", "LOCAL");

		List<Map<String, Object>> rows = rows();
		assertThat(rows).extracting(row -> row.get("type") + ":" + row.get("detail")).containsExactly(
				"STOP_ENTERED:LOCAL", "FAULT:FATAL GRIPPER_FAULT: 그리퍼 응답 없음", "STOP_CLEARED:LOCAL");
		assertThat(rows).extracting(row -> row.get("task_id")).containsOnly(task.getId());
		assertThat(((Timestamp) rows.getFirst().get("occurred_at")).toInstant())
			.isEqualTo(Instant.ofEpochMilli(TEN_O_CLOCK));
		assertThat(task(task.getId()).getStatus()).isEqualTo(TaskStatus.RUNNING);
	}

	/** 결정 (2026-11-03): 지시가 있는 이벤트는 그 지시의 작업에 붙는다. 재연결 뒤 늦게 온 이벤트도 그렇다 */
	@Test
	void lateEventIsRecordedWithItsOrdersTask() {
		Task first = startTask(EQUIPMENT);
		taskService.stop(first.getId(), operator());
		taskService.abort(first.getId(), operator(), robotId -> RobotView.UNKNOWN);
		Task second = startTask(EQUIPMENT);

		sendEvent("FAULT", "ord-" + first.getId() + "-1", "code", "LIDAR", "level", "WARNING");
		sendEvent("FAULT", null, "code", "LIDAR", "level", "WARNING");

		assertThat(rows()).extracting(row -> row.get("task_id")).containsExactly(first.getId(), second.getId());
	}

	@Test
	void eventsApiFiltersByTimeAndShowsNewestFirst() throws Exception {
		sendEvent("STOP_ENTERED", null, "source", "SERVER", "ts", TEN_O_CLOCK);
		sendEvent("STOP_CLEARED", null, "source", "SERVER", "ts", TEN_O_CLOCK + 60_000);
		sendEvent("FAULT", null, "code", "LIDAR", "level", "WARNING", "ts", TEN_O_CLOCK + 120_000);

		JsonNode all = JSON.readTree(get("/api/robots/" + ROBOT + "/events").body());

		assertThat(all.get("total").asLong()).isEqualTo(3);
		assertThat(all.get("items")).extracting(item -> item.get("type").asString())
			.containsExactly("FAULT", "STOP_CLEARED", "STOP_ENTERED");
		JsonNode newest = all.get("items").get(0);
		assertThat(newest.get("detail").asString()).isEqualTo("WARNING LIDAR");
		assertThat(newest.get("task_id").isNull()).as("작업이 없을 때").isTrue();
		assertThat(newest.get("occurred_at").asString()).isEqualTo("2026-10-30T10:02:00+09:00");
		assertThat(newest.get("received_at").asString()).endsWith("+09:00");

		JsonNode filtered = JSON.readTree(get("/api/robots/" + ROBOT
				+ "/events?from=2026-10-30T10:01:00%2B09:00&to=2026-10-30T10:02:00%2B09:00&size=1").body());

		assertThat(filtered.get("items")).singleElement()
			.satisfies(item -> assertThat(item.get("type").asString()).isEqualTo("STOP_CLEARED"));

		HttpResponse<String> unknown = get("/api/robots/mm-99/events");
		assertThat(unknown.statusCode()).isEqualTo(404);
		assertThat(JSON.readTree(unknown.body()).get("code").asString()).isEqualTo("ROBOT_NOT_FOUND");
		assertThat(get("/api/robots/" + ROBOT + "/events?from=2026-10-30T10:01:00").statusCode()).as("오프셋 없음")
			.isEqualTo(400);
	}

	/** 남긴 순서대로 */
	private List<Map<String, Object>> rows() {
		return jdbc.queryForList("SELECT type, detail, task_id, occurred_at, received_at FROM robot_event ORDER BY id");
	}

	private HttpResponse<String> get(String path) throws Exception {
		return http.send(HttpRequest.newBuilder(URI.create("http://localhost:" + port + path)).GET().build(),
				HttpResponse.BodyHandlers.ofString());
	}

}
