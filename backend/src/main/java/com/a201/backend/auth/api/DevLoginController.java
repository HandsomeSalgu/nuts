package com.a201.backend.auth.api;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContext;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.core.context.SecurityContextHolderStrategy;
import org.springframework.security.web.context.HttpSessionSecurityContextRepository;
import org.springframework.security.web.context.SecurityContextRepository;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;

import com.a201.backend.auth.OperatorPrincipal;
import com.a201.backend.auth.UserService;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;

/**
 * 개발용 로그인 (API 9.1). GitLab 없이 등록된 계정으로 로그인한다.
 * a201.auth.dev-login(AUTH_DEV_LOGIN) 이 true 일 때만 생긴다. 로컬·테스트에서만 켜고 운영·dev 서버에서는 켜지 않는다.
 */
@RestController
@ConditionalOnProperty(name = "a201.auth.dev-login", havingValue = "true")
class DevLoginController {

	private final UserService users;

	private final SecurityContextHolderStrategy contexts = SecurityContextHolder.getContextHolderStrategy();

	private final SecurityContextRepository sessions = new HttpSessionSecurityContextRepository();

	DevLoginController(UserService users) {
		this.users = users;
	}

	/** 없거나 꺼진 계정이면 401 이다 (LoginRejectedException → ApiExceptionHandler) */
	@PostMapping("/api/auth/dev-login")
	MeResponse login(@Valid @RequestBody DevLoginRequest body, HttpServletRequest request,
			HttpServletResponse response) {
		OperatorPrincipal principal = OperatorPrincipal.of(users.loginForDev(body.gitlabUsername()));
		if (request.getSession(false) != null) {
			// 로그인 전 세션 ID 를 그대로 쓰지 않는다 (세션 고정)
			request.changeSessionId();
		}
		SecurityContext context = contexts.createEmptyContext();
		context.setAuthentication(
				UsernamePasswordAuthenticationToken.authenticated(principal, null, principal.getAuthorities()));
		contexts.setContext(context);
		sessions.saveContext(context, request, response);
		return MeResponse.from(principal);
	}

	record DevLoginRequest(@NotBlank String gitlabUsername) {

	}

}
