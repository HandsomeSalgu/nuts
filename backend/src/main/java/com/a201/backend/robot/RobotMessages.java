package com.a201.backend.robot;

import java.util.List;
import java.util.Map;

import com.fasterxml.jackson.annotation.JsonInclude;

import com.a201.backend.task.OrderType;
import com.a201.backend.task.RobotOrder;
import com.a201.backend.task.StepType;

import tools.jackson.core.JacksonException;
import tools.jackson.databind.DeserializationFeature;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 로봇–서버 MQTT 메시지의 JSON 형식 (통신 규격 4장). 필드 이름은 camelCase, 시각은 UTC epoch ms 다.
 * 이벤트는 종류마다 필드가 달라 {@link RobotEvent} 가 따로 읽는다.
 */
final class RobotMessages {

	/** 통신 규격 2장. 필드만 더하면 소수점 자리가 오른다 */
	static final String SCHEMA_VERSION = "1.0";

	/** params 를 담은 즉시 명령(teleopStart·teleopEnd). 필드를 더해 소수점이 올랐다 (원격 조작 규격 4.1) */
	static final String SCHEMA_VERSION_WITH_PARAMS = "1.1";

	/** HTTP API 의 snake_case 와 섞이지 않게 따로 둔다. 모르는 필드는 무시한다 (통신 규격 2장 호환성) */
	static final JsonMapper JSON = JsonMapper.builder()
		.disable(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES)
		.build();

	private RobotMessages() {
	}

	/** 로봇 연결 상태 (통신 규격 4.1). connectionState: ONLINE, OFFLINE, CONNECTIONBROKEN */
	record Connection(String robotId, Long ts, String connectionState) {

	}

	/** 서버 → 로봇 지시 (통신 규격 4.4). validationId 는 사전 검증(FR-24)이 붙기 전까지 null 이다 */
	record Order(String schemaVersion, long ts, String robotId, String orderId, String workOrderId,
			OrderType orderType, String equipmentId, String bitId, String validationId, List<OrderStep> steps) {

		static Order of(String robotId, RobotOrder order, long ts) {
			List<OrderStep> steps = order.steps()
				.stream()
				.map(step -> new OrderStep(step.seq(), step.action(), step.params()))
				.toList();
			return new Order(SCHEMA_VERSION, ts, robotId, order.orderId(), order.workOrderId(), order.orderType(),
					order.equipmentId(), order.bitId(), null, steps);
		}

	}

	record OrderStep(int seq, StepType action, Map<String, Object> params) {

	}

	/** 서버 → 로봇 즉시 명령 (통신 규격 4.5). 운영자 조작 하나에 명령 하나를 보낸다 */
	record InstantActions(String schemaVersion, long ts, String robotId, List<InstantAction> actions) {

		static InstantActions of(String robotId, String actionId, String actionType, long ts) {
			return new InstantActions(SCHEMA_VERSION, ts, robotId,
					List.of(new InstantAction(actionId, actionType, null)));
		}

		/** params 를 담은 즉시 명령 (원격 조작 규격 4.1: teleopStart·teleopEnd 의 sessionId) */
		static InstantActions of(String robotId, String actionId, String actionType, Map<String, Object> params,
				long ts) {
			return new InstantActions(SCHEMA_VERSION_WITH_PARAMS, ts, robotId,
					List.of(new InstantAction(actionId, actionType, params)));
		}

	}

	/**
	 * @param actionType pause, resume, cancel (통신 규격 4.5), teleopStart, teleopEnd (원격 조작 규격 4.1)
	 * @param params     없으면 보내지 않는다
	 */
	record InstantAction(String actionId, String actionType,
			@JsonInclude(JsonInclude.Include.NON_NULL) Map<String, Object> params) {

	}

	/**
	 * 서버 → 로봇 원격 조작 명령 (원격 조작 규격 4.2). space 에 맞는 칸만 담고 나머지는 보내지 않는다.
	 *
	 * @param space JOINT, TCP, POINT
	 * @param joint 관절 이름 → 속도 비율 (JOINT)
	 * @param tcp   x, y, z, pitch → 속도 비율 (TCP)
	 * @param point x, y, z [m], 팔 받침 기준 (POINT)
	 * @param speed 다가가는 빠르기 비율 0~1 (POINT)
	 */
	@JsonInclude(JsonInclude.Include.NON_NULL)
	record Teleop(String schemaVersion, long ts, String robotId, String sessionId, long seq, String space,
			Map<String, Double> joint, Map<String, Double> tcp, Map<String, Double> point, Double speed,
			int spindle) {

	}

	/** 서버 → 로봇 손목 영상 화소 → 점 요청 (원격 조작 규격 4.6) */
	record TeleopLocate(String schemaVersion, long ts, String robotId, String requestId, double u, double v) {

	}

	/** 서버 연결 알림 (통신 규격 4.6). 로봇 메시지가 아니어서 robotId 가 없다 */
	record ServerConnection(String schemaVersion, long ts, String connectionState) {

	}

	static <T> T read(byte[] payload, Class<T> type) {
		try {
			T message = JSON.readValue(payload, type);
			if (message == null) {
				throw new InvalidRobotMessageException("빈 메시지");
			}
			return message;
		}
		catch (JacksonException e) {
			throw new InvalidRobotMessageException("JSON 을 읽지 못했다: " + e.getOriginalMessage(), e);
		}
	}

	/** 필드를 정하지 않은 메시지(telemetry)를 JSON 객체 그대로 읽는다 */
	static JsonNode readObject(byte[] payload) {
		try {
			JsonNode message = JSON.readTree(payload);
			if (message == null || !message.isObject()) {
				throw new InvalidRobotMessageException("JSON 객체가 아니다");
			}
			return message;
		}
		catch (JacksonException e) {
			throw new InvalidRobotMessageException("JSON 을 읽지 못했다: " + e.getOriginalMessage(), e);
		}
	}

	static byte[] write(Object message) {
		return JSON.writeValueAsBytes(message);
	}

}
