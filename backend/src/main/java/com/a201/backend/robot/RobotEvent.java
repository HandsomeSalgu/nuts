package com.a201.backend.robot;

import java.time.Instant;
import java.util.Locale;
import java.util.Objects;
import java.util.stream.Collectors;
import java.util.stream.Stream;

import com.a201.backend.task.EquipmentIds;
import com.a201.backend.task.FailureCode;
import com.a201.backend.task.FastenReport;
import com.a201.backend.task.FastenResult;
import com.a201.backend.task.InspectionReport;
import com.a201.backend.task.OrderReport;
import com.a201.backend.task.OrderResult;
import com.a201.backend.task.RobotVerdict;
import com.a201.backend.task.StepOutcome;
import com.a201.backend.task.StepReport;
import com.a201.backend.task.StepType;
import com.a201.backend.task.TorqueMark;

import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;

/**
 * 로봇이 보낸 이벤트 1건 (통신 규격 4.3). 공통 필드만 먼저 읽고, 종류별 필드는 작업에 넘길 때 읽는다.
 *
 * <p>값이 틀렸을 때: 실패 보고를 버리면 작업이 멈추지 않으므로(task-state.md 6장) 결과·실패 코드를 모르면 실패 쪽으로 받는다.
 * 단계 순번·단계 종류처럼 어느 기록에 붙일지 정하는 값이 틀리면 {@link InvalidRobotMessageException} 이다.
 *
 * @param orderId 관련 지시. FAULT·STOP_* 는 실행 중인 지시가 없으면 null
 * @param body    원문. ORDER_FINISHED 를 기다렸다 넘길 때 다시 읽는다
 */
record RobotEvent(String eventId, RobotEventType type, String robotId, String orderId, JsonNode body) {

	/** received_robot_event.event_id 길이 */
	static final int EVENT_ID_MAX_LENGTH = 64;

	/** task_order.order_id 길이. 이보다 길면 서버가 보낸 지시가 아니다 */
	static final int ORDER_ID_MAX_LENGTH = 30;

	static RobotEvent parse(byte[] payload) {
		JsonNode body;
		try {
			body = RobotMessages.JSON.readTree(payload);
		}
		catch (JacksonException e) {
			throw new InvalidRobotMessageException("JSON 을 읽지 못했다: " + e.getOriginalMessage(), e);
		}
		return of(body);
	}

	static RobotEvent of(JsonNode body) {
		if (body == null || !body.isObject()) {
			throw new InvalidRobotMessageException("이벤트가 JSON 객체가 아니다");
		}
		String eventId = text(body, "eventId");
		if (eventId == null || eventId.isBlank() || eventId.length() > EVENT_ID_MAX_LENGTH) {
			throw new InvalidRobotMessageException("eventId 가 없거나 " + EVENT_ID_MAX_LENGTH + "자를 넘는다: " + eventId);
		}
		RobotEventType type = valueOf(RobotEventType.class, text(body, "type"));
		if (type == null) {
			throw new InvalidRobotMessageException("모르는 이벤트 종류: " + text(body, "type"));
		}
		String orderId = text(body, "orderId");
		if (orderId != null && orderId.length() > ORDER_ID_MAX_LENGTH) {
			throw new InvalidRobotMessageException("orderId 가 " + ORDER_ID_MAX_LENGTH + "자를 넘는다: " + orderId);
		}
		return new RobotEvent(eventId, type, text(body, "robotId"), orderId, body);
	}

	/** STEP_STARTED·STEP_FINISHED 의 단계 순번 (지시 안, 1부터) */
	int stepSeq() {
		Integer seq = integer("stepSeq");
		if (seq == null || seq < 1) {
			throw new InvalidRobotMessageException(type + " 의 stepSeq 가 1 이상의 정수가 아니다: " + body.get("stepSeq"));
		}
		return seq;
	}

	/** STEP_STARTED·STEP_FINISHED 의 단계 종류 */
	StepType action() {
		StepType action = valueOf(StepType.class, text(body, "action"));
		if (action == null) {
			throw new InvalidRobotMessageException(type + " 의 단계 종류를 모른다: " + text(body, "action"));
		}
		return action;
	}

	Instant startedAt() {
		return instant("startedAt");
	}

	/** 로봇이 보낸 시각 (공통 필드 ts). 없으면 null */
	Instant sentAt() {
		return instant("ts");
	}

	/** STOP_ENTERED·STOP_CLEARED 의 정지 출처 (SERVER·LOCAL) */
	String stopSource() {
		return text(body, "source");
	}

	/** FAULT 를 사람이 읽을 한 줄로: "{level} {code}: {detail}". 없는 값은 뺀다 */
	String faultSummary() {
		String head = Stream.of(text(body, "level"), text(body, "code"))
			.filter(Objects::nonNull)
			.collect(Collectors.joining(" "));
		String detail = text(body, "detail");
		if (detail == null) {
			return head.isEmpty() ? null : head;
		}
		return head.isEmpty() ? detail : head + ": " + detail;
	}

	/** STEP_FINISHED. 결과를 모르면 실패로, 실패인데 코드가 없거나 모르는 코드면 INTERNAL_ERROR 로 받는다 */
	StepReport stepReport() {
		StepOutcome result = valueOf(StepOutcome.class, text(body, "result"));
		return new StepReport(stepSeq(), action(), result == null ? StepOutcome.FAILED : result, integer("retries"),
				valueOf(FailureCode.class, text(body, "failureCode")), text(body, "detail"), startedAt(),
				instant("finishedAt"), text(body, "bitId"));
	}

	/** ORDER_FINISHED. 결과를 모르면 실패로, 실패인데 코드가 없거나 모르는 코드면 INTERNAL_ERROR 로 받는다 */
	OrderReport orderReport() {
		OrderResult result = valueOf(OrderResult.class, text(body, "result"));
		return new OrderReport(result == null ? OrderResult.FAILED : result, integer("failedStepSeq"),
				valueOf(FailureCode.class, text(body, "failureCode")));
	}

	/** ORDER_FINISHED 가 오기 전에 그 지시에서 보낸 이벤트 수. 로봇이 보내지 않으면 null */
	Integer eventCount() {
		return integer("eventCount");
	}

	/** INSPECTION_RESULT. 판정을 모르면 UNKNOWN(판정 불가)으로 받는다. 근거는 첫 번째 주소만 남긴다 */
	InspectionReport inspectionReport() {
		RobotVerdict verdict = valueOf(RobotVerdict.class, text(body, "robotVerdict"));
		JsonNode evidence = body.get("evidence");
		String evidenceUrl = evidence != null && evidence.isArray() && !evidence.isEmpty()
				? text(evidence.get(0), "url") : null;
		return new InspectionReport(boltId(), valueOf(TorqueMark.class, text(body, "torqueMark")),
				verdict == null ? RobotVerdict.UNKNOWN : verdict, evidenceUrl);
	}

	/** FASTEN_RESULT. 결과를 모르면 NG 로 받는다 */
	FastenReport fastenReport() {
		FastenResult result = valueOf(FastenResult.class, text(body, "result"));
		JsonNode revolutions = body.get("revolutions");
		return new FastenReport(boltId(), text(body, "bitId"),
				revolutions != null && revolutions.isNumber() ? revolutions.floatValue() : null,
				text(body, "stopReason"), result == null ? FastenResult.NG : result);
	}

	private String boltId() {
		try {
			return EquipmentIds.normalizeBoltId(text(body, "boltId"));
		}
		catch (IllegalArgumentException e) {
			throw new InvalidRobotMessageException(e.getMessage(), e);
		}
	}

	/** 없거나 정수가 아니면 null. 부가 정보가 틀렸다고 결과 보고를 버리지 않는다 */
	private Integer integer(String field) {
		JsonNode value = body.get(field);
		return value != null && value.isNumber() && value.canConvertToInt() ? value.asInt() : null;
	}

	/** epoch ms. 없거나 숫자가 아니면 null */
	private Instant instant(String field) {
		JsonNode value = body.get(field);
		return value != null && value.isNumber() && value.canConvertToLong() ? Instant.ofEpochMilli(value.asLong())
				: null;
	}

	private static String text(JsonNode node, String field) {
		JsonNode value = node == null ? null : node.get(field);
		return value == null || value.isNull() ? null : value.asString();
	}

	/** 값 목록에 없으면 null */
	private static <E extends Enum<E>> E valueOf(Class<E> type, String value) {
		if (value == null) {
			return null;
		}
		try {
			return Enum.valueOf(type, value.strip().toUpperCase(Locale.ROOT));
		}
		catch (IllegalArgumentException e) {
			return null;
		}
	}

}
