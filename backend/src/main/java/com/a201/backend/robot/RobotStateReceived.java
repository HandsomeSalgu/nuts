package com.a201.backend.robot;

/**
 * 로봇 {@code state} 를 받아 {@link RobotStateStore} 에 넣었다는 알림 (통신 규격 4.2, 1Hz 와 변화 시).
 * retain 된 값을 다시 받았을 때도 낸다. 관제 실시간 전송이 {@code robot.status} 로 보낸다.
 */
public record RobotStateReceived(String robotId) {

}
