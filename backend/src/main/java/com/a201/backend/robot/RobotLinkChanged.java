package com.a201.backend.robot;

/**
 * 로봇 연결 상태({@code connection}, 통신 규격 4.1)가 바뀌었다는 알림. retain 으로 같은 값을 다시 받으면 내지 않는다.
 * 관제 실시간 전송이 {@code robot.link} 로 보낸다. 연결 기록(robot_event)은 #98 에서 붙인다.
 */
public record RobotLinkChanged(String robotId) {

}
