package com.a201.backend.auth;

import java.io.IOException;
import java.util.LinkedHashMap;
import java.util.Map;

import org.springframework.http.MediaType;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.core.AuthenticationException;
import org.springframework.security.web.AuthenticationEntryPoint;
import org.springframework.security.web.access.AccessDeniedHandler;
import org.springframework.security.web.csrf.CsrfException;

import com.a201.backend.web.ErrorCode;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import tools.jackson.databind.json.JsonMapper;

/**
 * Spring Security 가 막은 요청(401, 403)도 다른 API 오류처럼 Problem Details + code 로 보낸다 (API 2.3).
 * 컨트롤러에 닿기 전이라 ApiExceptionHandler 를 거치지 않으므로 같은 모양을 여기서 만든다.
 */
final class SecurityProblemHandler implements AuthenticationEntryPoint, AccessDeniedHandler {

	private final JsonMapper json;

	SecurityProblemHandler(JsonMapper json) {
		this.json = json;
	}

	@Override
	public void commence(HttpServletRequest request, HttpServletResponse response, AuthenticationException e)
			throws IOException {
		write(request, response, ErrorCode.UNAUTHENTICATED, "로그인이 필요하다");
	}

	@Override
	public void handle(HttpServletRequest request, HttpServletResponse response, AccessDeniedException e)
			throws IOException {
		String detail = (e instanceof CsrfException)
				? "CSRF 토큰이 없거나 맞지 않다. XSRF-TOKEN 쿠키 값을 X-XSRF-TOKEN 헤더에 넣는다"
				: "권한이 없다";
		write(request, response, ErrorCode.FORBIDDEN, detail);
	}

	private void write(HttpServletRequest request, HttpServletResponse response, ErrorCode code, String detail)
			throws IOException {
		Map<String, Object> problem = new LinkedHashMap<>();
		problem.put("title", code.status().getReasonPhrase());
		problem.put("status", code.status().value());
		problem.put("detail", detail);
		problem.put("instance", request.getRequestURI());
		problem.put("code", code.name());
		response.setStatus(code.status().value());
		response.setContentType(MediaType.APPLICATION_PROBLEM_JSON_VALUE);
		response.setCharacterEncoding("UTF-8");
		json.writeValue(response.getOutputStream(), problem);
	}

}
