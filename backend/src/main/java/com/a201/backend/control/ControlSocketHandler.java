package com.a201.backend.control;

import org.springframework.stereotype.Component;
import org.springframework.web.socket.CloseStatus;
import org.springframework.web.socket.TextMessage;
import org.springframework.web.socket.WebSocketSession;
import org.springframework.web.socket.handler.TextWebSocketHandler;

/** 관제 화면 연결 /ws/control (API 10.1). 서버가 보내기만 하고, 화면이 보낸 메시지는 무시한다. */
@Component
class ControlSocketHandler extends TextWebSocketHandler {

	private final ControlBroadcaster broadcaster;

	ControlSocketHandler(ControlBroadcaster broadcaster) {
		this.broadcaster = broadcaster;
	}

	@Override
	public void afterConnectionEstablished(WebSocketSession session) {
		broadcaster.open(session);
	}

	@Override
	public void afterConnectionClosed(WebSocketSession session, CloseStatus status) {
		broadcaster.close(session);
	}

	@Override
	protected void handleTextMessage(WebSocketSession session, TextMessage message) {
		// 화면 → 서버 메시지는 없다 (API 10.2). 조작은 HTTP API 로 한다
	}

}
