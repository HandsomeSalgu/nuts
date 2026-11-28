package com.a201.backend.auth;

import java.io.IOException;
import java.util.Map;
import java.util.Optional;

import org.springframework.http.HttpHeaders;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContext;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.core.context.SecurityContextHolderStrategy;
import org.springframework.security.web.util.matcher.RequestMatcher;
import org.springframework.web.filter.OncePerRequestFilter;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

/**
 * 설비 장치의 엔드포인트(API 6.4, 7.1)에서 Authorization: Bearer 장치 키를 확인한다 (API 9.2).
 * 맞으면 이 요청에만 {@link DevicePrincipal} 로 인증하고 세션에 남기지 않는다. 틀리거나 없으면 그대로 넘겨
 * 인가 단계가 401 을 낸다. 빈으로 두면 Spring Boot 가 서블릿 필터로도 등록하므로 {@link SecurityConfig} 안에서만 만든다.
 */
final class DeviceKeyFilter extends OncePerRequestFilter {

	private static final String BEARER = "Bearer ";

	private final Map<String, String> keysByHash;

	private final RequestMatcher deviceEndpoints;

	private final SecurityContextHolderStrategy contexts = SecurityContextHolder.getContextHolderStrategy();

	DeviceKeyFilter(Map<String, String> keysByHash, RequestMatcher deviceEndpoints) {
		this.keysByHash = keysByHash;
		this.deviceEndpoints = deviceEndpoints;
	}

	@Override
	protected boolean shouldNotFilter(HttpServletRequest request) {
		return !deviceEndpoints.matches(request);
	}

	@Override
	protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
			throws ServletException, IOException {
		String header = request.getHeader(HttpHeaders.AUTHORIZATION);
		if (header != null && header.regionMatches(true, 0, BEARER, 0, BEARER.length())) {
			Optional<String> equipmentId = DeviceKeys.equipmentOf(keysByHash, header.substring(BEARER.length()).strip());
			if (equipmentId.isPresent()) {
				DevicePrincipal device = new DevicePrincipal(equipmentId.get());
				SecurityContext context = contexts.createEmptyContext();
				context.setAuthentication(
						UsernamePasswordAuthenticationToken.authenticated(device, null, DevicePrincipal.AUTHORITIES));
				contexts.setContext(context);
			}
		}
		chain.doFilter(request, response);
	}

}
