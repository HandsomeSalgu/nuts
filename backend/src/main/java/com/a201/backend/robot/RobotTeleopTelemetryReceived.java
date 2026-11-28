package com.a201.backend.robot;

import tools.jackson.databind.JsonNode;

/**
 * 로봇 원격 조작 telemetry 를 받았다는 알림 (원격 조작 규격 4.6, 4.7). 저장하지 않는다.
 * 터치 위치 답은 {@link TeleopSessions} 가 기다리던 요청에 넘기고, 공구 축은 원격 조작 화면(/ws/teleop)에 전달한다.
 *
 * @param kind locate (터치 위치 답), aim (공구 축)
 * @param data 로봇이 보낸 JSON 그대로 (camelCase)
 */
public record RobotTeleopTelemetryReceived(String robotId, String kind, JsonNode data) {

}
