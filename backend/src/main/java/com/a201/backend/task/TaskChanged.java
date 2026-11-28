package com.a201.backend.task;

/**
 * 작업이 바뀌었다는 알림. 작업을 만들거나 시작했을 때, 로봇 보고를 작업에 반영했을 때 {@link TaskService} 가 트랜잭션 안에서 발행한다.
 * 관제 실시간 전송이 커밋된 뒤에 받아 화면에 보낸다. 롤백되면 받지 않는다.
 */
public record TaskChanged(long taskId) {

}
