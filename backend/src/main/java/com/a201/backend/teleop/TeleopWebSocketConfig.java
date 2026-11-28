package com.a201.backend.teleop;

import java.util.Arrays;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.socket.config.annotation.WebSocketConfigurer;
import org.springframework.web.socket.config.annotation.WebSocketHandlerRegistry;

/**
 * 원격 조작 연결 /ws/teleop (API 10.4). 인증·출처는 /ws/control 과 같다 (API 10.1):
 * 연결 요청(HTTP)을 Spring Security 가 세션 쿠키로 인증하고, 다른 출처는 a201.control.allowed-origins 에 적는다.
 * WebSocket 은 control 패키지의 @EnableWebSocket 으로 켜져 있다.
 */
@Configuration(proxyBeanMethods = false)
class TeleopWebSocketConfig implements WebSocketConfigurer {

	static final String PATH = "/ws/teleop";

	private final TeleopSocketHandler handler;

	private final String[] allowedOrigins;

	TeleopWebSocketConfig(TeleopSocketHandler handler,
			@Value("${a201.control.allowed-origins:}") String[] allowedOrigins) {
		this.handler = handler;
		this.allowedOrigins = Arrays.stream(allowedOrigins)
			.map(String::trim)
			.filter(origin -> !origin.isEmpty())
			.toArray(String[]::new);
	}

	@Override
	public void registerWebSocketHandlers(WebSocketHandlerRegistry registry) {
		registry.addHandler(handler, PATH).setAllowedOriginPatterns(allowedOrigins);
	}

}
