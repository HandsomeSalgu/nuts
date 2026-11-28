package com.a201.backend.robot;

import tools.jackson.databind.JsonNode;

/**
 * 로봇 {@code telemetry} 를 받았다는 알림 (통신 규격 3장, 10Hz). 저장하지 않고 관제 화면에 전달만 한다.
 *
 * @param kind joints, base, bit
 * @param data 로봇이 보낸 JSON 그대로. 필드는 HW가 정한다
 */
public record RobotTelemetryReceived(String robotId, String kind, JsonNode data) {

}
