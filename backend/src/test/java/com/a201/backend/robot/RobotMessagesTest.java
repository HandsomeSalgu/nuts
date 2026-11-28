package com.a201.backend.robot;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.List;
import java.util.Map;

import org.eclipse.paho.mqttv5.common.MqttMessage;
import org.junit.jupiter.api.Test;

import com.a201.backend.robot.RobotState.ActionState;
import com.a201.backend.robot.RobotState.Pose;
import com.a201.backend.task.FailureCode;
import com.a201.backend.task.OrderResult;
import com.a201.backend.task.OrderType;
import com.a201.backend.task.RobotOrder;
import com.a201.backend.task.StepOutcome;
import com.a201.backend.task.StepReport;
import com.a201.backend.task.StepType;

import tools.jackson.databind.JsonNode;

/** 로봇 메시지 해석과 지시 형식 (통신 규격 4장). 예시 JSON 은 규격에 적힌 것 그대로다. */
class RobotMessagesTest {

	@Test
	void readsStateExampleAndIgnoresUnknownFields() {
		RobotState state = RobotMessages.read(bytes("""
				{
				  "schemaVersion": "1.0",
				  "ts": 1792022400123,
				  "robotId": "mm-01",
				  "mode": "AUTO",
				  "orderId": "ord-17-1",
				  "orderState": "RUNNING",
				  "rejectedOrder": null,
				  "stepSeq": 2,
				  "stepAction": "DOCK",
				  "pose": { "x": 1.25, "y": -0.40, "theta": 1.571 },
				  "bitId": "HEX3",
				  "battery": [ { "pack": "base", "percent": 76 } ],
				  "errors": [],
				  "actionStates": [
				    { "actionId": "ia-31", "actionType": "pause", "status": "FINISHED", "reason": null }
				  ],
				  "fieldAddedLater": { "any": 1 }
				}"""), RobotState.class);

		assertThat(state.mode()).isEqualTo("AUTO");
		assertThat(state.orderId()).isEqualTo("ord-17-1");
		assertThat(state.orderState()).isEqualTo("RUNNING");
		assertThat(state.rejectedOrder()).isNull();
		assertThat(state.stepSeq()).isEqualTo(2);
		assertThat(state.pose()).isEqualTo(new Pose(1.25, -0.40, 1.571));
		assertThat(state.actionStates()).containsExactly(new ActionState("ia-31", "pause", "FINISHED", null));
	}

	@Test
	void readsFailedStepFinishedExample() {
		RobotEvent event = RobotEvent.parse(bytes("""
				{
				  "schemaVersion": "1.0", "ts": 1792022532400, "robotId": "mm-01",
				  "eventId": "0b8e7f1c-5d2a-4c3b-9e6f-1a2b3c4d5e6f", "type": "STEP_FINISHED",
				  "orderId": "ord-17-2", "workOrderId": "wo-17",
				  "stepSeq": 1, "action": "CHANGE_BIT",
				  "result": "FAILED", "retries": 3, "failureCode": "BIT_CHANGE_FAILED",
				  "detail": "포켓 1에서 비트를 잡지 못함",
				  "startedAt": 1792022521000, "finishedAt": 1792022532400, "bitId": null
				}"""));

		assertThat(event.eventId()).isEqualTo("0b8e7f1c-5d2a-4c3b-9e6f-1a2b3c4d5e6f");
		assertThat(event.type()).isEqualTo(RobotEventType.STEP_FINISHED);
		assertThat(event.orderId()).isEqualTo("ord-17-2");
		assertThat(event.stepReport()).isEqualTo(new StepReport(1, StepType.CHANGE_BIT, StepOutcome.FAILED, 3,
				FailureCode.BIT_CHANGE_FAILED, "포켓 1에서 비트를 잡지 못함", Instant.ofEpochMilli(1792022521000L),
				Instant.ofEpochMilli(1792022532400L), null));
	}

	@Test
	void unknownFailureCodeOfFailedReportBecomesInternalError() {
		RobotEvent step = RobotEvent.parse(bytes("""
				{ "eventId": "e-1", "type": "STEP_FINISHED", "orderId": "ord-1-1", "robotId": "mm-01",
				  "stepSeq": 1, "action": "NAVIGATE", "result": "FAILED", "failureCode": "NEW_CODE_FROM_ROBOT" }"""));
		RobotEvent order = RobotEvent.parse(bytes("""
				{ "eventId": "e-2", "type": "ORDER_FINISHED", "orderId": "ord-1-1", "robotId": "mm-01",
				  "result": "FAILED", "failureCode": "NEW_CODE_FROM_ROBOT", "eventCount": 2 }"""));

		assertThat(step.stepReport().failureCode()).isEqualTo(FailureCode.INTERNAL_ERROR);
		assertThat(order.orderReport().result()).isEqualTo(OrderResult.FAILED);
		assertThat(order.orderReport().failureCode()).isEqualTo(FailureCode.INTERNAL_ERROR);
		assertThat(order.eventCount()).isEqualTo(2);
	}

	@Test
	void rejectsUnknownActionTypeBrokenJsonAndMissingEventId() {
		RobotEvent unknownAction = RobotEvent.parse(bytes("""
				{ "eventId": "e-3", "type": "STEP_STARTED", "orderId": "ord-1-1", "robotId": "mm-01",
				  "stepSeq": 1, "action": "JUMP" }"""));

		assertThatThrownBy(unknownAction::action).isInstanceOf(InvalidRobotMessageException.class);
		RobotEvent zeroStep = RobotEvent.parse(bytes("""
				{ "eventId": "e-5", "type": "STEP_FINISHED", "orderId": "ord-1-1", "robotId": "mm-01",
				  "stepSeq": 0, "action": "NAVIGATE", "result": "SUCCEEDED" }"""));
		assertThatThrownBy(zeroStep::stepReport).as("단계 순번은 1부터").isInstanceOf(InvalidRobotMessageException.class);
		assertThatThrownBy(() -> RobotEvent.parse(bytes("""
				{ "eventId": "e-4", "type": "DANCE", "orderId": "ord-1-1", "robotId": "mm-01" }""")))
			.isInstanceOf(InvalidRobotMessageException.class);
		assertThatThrownBy(() -> RobotEvent.parse(bytes("{ \"eventId\": ")))
			.isInstanceOf(InvalidRobotMessageException.class);
		assertThatThrownBy(() -> RobotEvent.parse(bytes("""
				{ "type": "STEP_STARTED", "orderId": "ord-1-1", "robotId": "mm-01" }""")))
			.isInstanceOf(InvalidRobotMessageException.class);
		assertThatThrownBy(() -> RobotMessages.read(bytes("[1, 2"), RobotState.class))
			.isInstanceOf(InvalidRobotMessageException.class);
	}

	@Test
	void inspectionOrderMatchesProtocolFormat() {
		RobotOrder order = new RobotOrder("ord-17-1", "wo-17", OrderType.INSPECTION, "eq-lin-01", null,
				List.of(new RobotOrder.Step(1, StepType.NAVIGATE, Map.of("target", "eq-lin-01.dock")),
						new RobotOrder.Step(2, StepType.DOCK, Map.of("equipmentId", "eq-lin-01")),
						new RobotOrder.Step(3, StepType.CHECK_BOLT,
								Map.of("boltIds", List.of("eq-lin-01-b01"), "method", "TORQUE_MARK"))));

		MqttMessage message = RobotPublisher.orderMessage("mm-01", order, 1792022460000L);

		assertThat(message.getQos()).isEqualTo(1);
		assertThat(message.isRetained()).isFalse();
		assertThat(message.getProperties().getMessageExpiryInterval()).isEqualTo(3L);
		JsonNode json = RobotMessages.JSON.readTree(message.getPayload());
		assertThat(json.propertyNames()).containsExactly("schemaVersion", "ts", "robotId", "orderId", "workOrderId",
				"orderType", "equipmentId", "bitId", "validationId", "steps");
		assertThat(json.get("schemaVersion").asString()).isEqualTo("1.0");
		assertThat(json.get("ts").asLong()).isEqualTo(1792022460000L);
		assertThat(json.get("robotId").asString()).isEqualTo("mm-01");
		assertThat(json.get("orderType").asString()).isEqualTo("INSPECTION");
		assertThat(json.get("equipmentId").asString()).isEqualTo("eq-lin-01");
		assertThat(json.get("bitId").isNull()).isTrue();
		assertThat(json.get("validationId").isNull()).isTrue();
		JsonNode checkBolt = json.get("steps").get(2);
		assertThat(checkBolt.get("seq").asInt()).isEqualTo(3);
		assertThat(checkBolt.get("action").asString()).isEqualTo("CHECK_BOLT");
		assertThat(checkBolt.get("params").get("boltIds").get(0).asString()).isEqualTo("eq-lin-01-b01");
		assertThat(checkBolt.get("params").get("method").asString()).isEqualTo("TORQUE_MARK");
	}

	private static byte[] bytes(String json) {
		return json.getBytes(StandardCharsets.UTF_8);
	}

}
