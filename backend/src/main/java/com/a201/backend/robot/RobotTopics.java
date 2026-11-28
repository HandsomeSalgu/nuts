package com.a201.backend.robot;

import java.util.Optional;
import java.util.Set;

/** 로봇–서버 MQTT 토픽 (통신 규격 3장). */
final class RobotTopics {

	private static final String PREFIX = "mm/v1/";

	/**
	 * 서버가 구독하는 로봇 토픽. {@code +}는 한 단계만 맞아 설비 토픽(mm/v1/equipment/{id}/state)과 섞이지 않는다.
	 * telemetry 는 세션을 유지하지 않는 연결로 따로 구독한다 ({@link #TELEMETRY_SUBSCRIPTION}).
	 */
	static final String[] SUBSCRIPTIONS = { PREFIX + "+/connection", PREFIX + "+/state", PREFIX + "+/event" };

	/** 로봇 telemetry (통신 규격 3장, QoS 0, 10Hz). {@link RobotTelemetryLink} 가 구독한다 */
	static final String TELEMETRY_SUBSCRIPTION = PREFIX + "+/telemetry/#";

	private static final String TELEMETRY = "telemetry";

	/** 관제 화면에 전달하는 telemetry 종류 (API 10.2 robot.telemetry) */
	private static final Set<String> TELEMETRY_KINDS = Set.of("joints", "base", "bit");

	/** telemetry/teleop/{종류} (원격 조작 규격 4.6, 4.7) */
	private static final String TELEOP = "teleop";

	/** 원격 조작 telemetry 종류: 터치 위치 답(locate), 공구 축(aim) */
	private static final Set<String> TELEOP_TELEMETRY_KINDS = Set.of("locate", "aim");

	/** 서버가 살아 있는지 로봇이 아는 토픽 (통신 규격 4.6). mm/v1/+/connection 에도 걸리므로 받으면 무시한다 */
	static final String SERVER_CONNECTION = PREFIX + "server/connection";

	private static final String SERVER = "server";

	/** 로봇 ID 로 쓰지 않는 이름. 서버·설비 토픽과 겹친다 (통신 규격 2장) */
	private static final Set<String> RESERVED_ROBOT_IDS = Set.of(SERVER, "equipment");

	private RobotTopics() {
	}

	/**
	 * 설정한 로봇 ID(a201.robot-id, 환경 변수 ROBOT_ID)를 그대로 돌려준다. 비었거나, 토픽 구분자·와일드카드(/ + #)나 공백이 있거나,
	 * 서버·설비 토픽과 겹치는 이름이면 예외를 던져 서버가 시작하지 않게 한다. 잘못된 값으로 뜨면 로봇 메시지를 모두 모르는 로봇으로 버리거나
	 * 지시를 엉뚱한 토픽에 보낸다.
	 */
	static String requireRobotId(String robotId) {
		if (robotId == null || robotId.isEmpty() || RESERVED_ROBOT_IDS.contains(robotId) || robotId.chars()
			.anyMatch(c -> c == '/' || c == '+' || c == '#' || Character.isWhitespace(c))) {
			throw new IllegalStateException("로봇 ID(a201.robot-id, 환경 변수 ROBOT_ID)로 쓸 수 없는 값이다: '" + robotId + "'");
		}
		return robotId;
	}

	static String order(String robotId) {
		return PREFIX + robotId + "/order";
	}

	static String instantActions(String robotId) {
		return PREFIX + robotId + "/instantActions";
	}

	/** 원격 조작 명령 (원격 조작 규격 4.2, QoS 0) */
	static String teleop(String robotId) {
		return PREFIX + robotId + "/" + TELEOP;
	}

	/** 손목 영상 화소 → 점 요청 (원격 조작 규격 4.6, QoS 0) */
	static String teleopLocate(String robotId) {
		return PREFIX + robotId + "/" + TELEOP + "/locate";
	}

	/** 로봇이 보낸 토픽이면 로봇 ID 와 종류. 서버 자신의 토픽이나 모르는 토픽이면 비어 있다 */
	static Optional<Topic> parse(String topic) {
		if (topic == null || !topic.startsWith(PREFIX)) {
			return Optional.empty();
		}
		String[] parts = topic.substring(PREFIX.length()).split("/", -1);
		if (parts.length != 2 || parts[0].isEmpty() || SERVER.equals(parts[0])) {
			return Optional.empty();
		}
		return Kind.of(parts[1]).map(kind -> new Topic(parts[0], kind));
	}

	/** mm/v1/{robotId}/telemetry/{kind} 이면 로봇 ID 와 종류. 모르는 종류이거나 더 깊은 토픽이면 비어 있다 */
	static Optional<TelemetryTopic> parseTelemetry(String topic) {
		if (topic == null || !topic.startsWith(PREFIX)) {
			return Optional.empty();
		}
		String[] parts = topic.substring(PREFIX.length()).split("/", -1);
		if (parts.length != 3 || parts[0].isEmpty() || SERVER.equals(parts[0]) || !TELEMETRY.equals(parts[1])
				|| !TELEMETRY_KINDS.contains(parts[2])) {
			return Optional.empty();
		}
		return Optional.of(new TelemetryTopic(parts[0], parts[2]));
	}

	/**
	 * mm/v1/{robotId}/telemetry/teleop/{locate|aim} 이면 로봇 ID 와 종류(locate, aim). 아니면 비어 있다
	 * (원격 조작 규격 4.6, 4.7)
	 */
	static Optional<TelemetryTopic> parseTeleopTelemetry(String topic) {
		if (topic == null || !topic.startsWith(PREFIX)) {
			return Optional.empty();
		}
		String[] parts = topic.substring(PREFIX.length()).split("/", -1);
		if (parts.length != 4 || parts[0].isEmpty() || SERVER.equals(parts[0]) || !TELEMETRY.equals(parts[1])
				|| !TELEOP.equals(parts[2]) || !TELEOP_TELEMETRY_KINDS.contains(parts[3])) {
			return Optional.empty();
		}
		return Optional.of(new TelemetryTopic(parts[0], parts[3]));
	}

	record Topic(String robotId, Kind kind) {

	}

	record TelemetryTopic(String robotId, String kind) {

	}

	enum Kind {

		CONNECTION("connection"), STATE("state"), EVENT("event");

		private final String suffix;

		Kind(String suffix) {
			this.suffix = suffix;
		}

		static Optional<Kind> of(String suffix) {
			for (Kind kind : values()) {
				if (kind.suffix.equals(suffix)) {
					return Optional.of(kind);
				}
			}
			return Optional.empty();
		}

	}

}
