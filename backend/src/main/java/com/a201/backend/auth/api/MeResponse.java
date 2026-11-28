package com.a201.backend.auth.api;

import com.a201.backend.auth.OperatorPrincipal;
import com.a201.backend.auth.Role;

/** 로그인한 운영자 (API 9.1 GET /api/auth/me) */
public record MeResponse(long id, String gitlabUsername, String displayName, Role role) {

	static MeResponse from(OperatorPrincipal principal) {
		return new MeResponse(principal.userId(), principal.gitlabUsername(), principal.displayName(),
				principal.role());
	}

}
