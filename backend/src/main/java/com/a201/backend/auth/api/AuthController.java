package com.a201.backend.auth.api;

import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.a201.backend.auth.OperatorPrincipal;

/**
 * 로그인한 운영자 정보 (API 9.1). 로그인(GitLab)과 로그아웃은 Spring Security 필터가 받는다 (SecurityConfig).
 */
@RestController
@RequestMapping("/api/auth")
class AuthController {

	@GetMapping("/me")
	MeResponse me(@AuthenticationPrincipal OperatorPrincipal principal) {
		return MeResponse.from(principal);
	}

}
