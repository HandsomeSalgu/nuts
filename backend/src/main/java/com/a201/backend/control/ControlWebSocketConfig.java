package com.a201.backend.control;

import java.util.Arrays;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.socket.config.annotation.EnableWebSocket;
import org.springframework.web.socket.config.annotation.WebSocketConfigurer;
import org.springframework.web.socket.config.annotation.WebSocketHandlerRegistry;

/**
 * 관제 실시간 연결 /ws/control (API 10.1).
 * 기본은 같은 출처(Caddy 뒤의 관제 화면)만 받는다. FE 개발 서버처럼 다른 출처는 a201.control.allowed-origins 에 적는다.
 * 연결 요청(HTTP)은 Spring Security 가 세션 쿠키로 인증한다 (API 9.1, SecurityConfig). 로그인하지 않았으면 401 이다.
 */
@Configuration(proxyBeanMethods = false)
@EnableWebSocket
class ControlWebSocketConfig implements WebSocketConfigurer {

	static final String PATH = "/ws/control";

	private final ControlSocketHandler handler;

	private final String[] allowedOrigins;

	ControlWebSocketConfig(ControlSocketHandler handler,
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
