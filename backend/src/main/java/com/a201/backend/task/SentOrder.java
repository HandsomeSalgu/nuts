package com.a201.backend.task;

/** 보냈고 아직 수락·거절이 없는 지시 (task_order.status = SENT). 응답 없음을 판단할 때 쓴다 (통신 규격 6.1). */
public record SentOrder(String orderId, String robotId) {

}
