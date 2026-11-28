package com.a201.backend.auth;

import java.io.IOException;
import java.util.Optional;

import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContext;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.core.context.SecurityContextHolderStrategy;
import org.springframework.web.filter.OncePerRequestFilter;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import jakarta.servlet.http.HttpSession;

/**
 * 세션의 운영자를 요청마다 DB 에서 다시 읽는다 (API 9.1).
 * 관리자가 계정을 끄면 세션을 끊어 401 이 되고, 역할을 바꾸면 다음 요청부터 바뀐다.
 * 바꾼 인증은 이 요청에만 쓰고 세션에 다시 저장하지 않는다.
 * 빈으로 두면 Spring Boot 가 서블릿 필터로도 등록하므로 {@link SecurityConfig} 안에서만 만든다.
 */
final class AccountRefreshFilter extends OncePerRequestFilter {

	private final UserService users;

	private final SecurityContextHolderStrategy contexts = SecurityContextHolder.getContextHolderStrategy();

	AccountRefreshFilter(UserService users) {
		this.users = users;
	}

	@Override
	protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
			throws ServletException, IOException {
		Authentication authentication = contexts.getContext().getAuthentication();
		if (authentication != null && authentication.getPrincipal() instanceof OperatorPrincipal principal) {
			Optional<AppUser> account = users.activeAccount(principal.userId());
			SecurityContext context = contexts.createEmptyContext();
			if (account.isPresent()) {
				OperatorPrincipal fresh = OperatorPrincipal.of(account.get());
				context.setAuthentication(
						UsernamePasswordAuthenticationToken.authenticated(fresh, null, fresh.getAuthorities()));
			}
			else {
				HttpSession session = request.getSession(false);
				if (session != null) {
					session.invalidate();
				}
			}
			contexts.setContext(context);
		}
		chain.doFilter(request, response);
	}

}
