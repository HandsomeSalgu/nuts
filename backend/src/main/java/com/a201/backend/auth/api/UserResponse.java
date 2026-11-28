package com.a201.backend.auth.api;

import static com.a201.backend.task.api.TaskResponse.kst;

import java.time.OffsetDateTime;

import com.a201.backend.auth.AppUser;
import com.a201.backend.auth.Role;

/**
 * 계정 목록 항목 (API 9.4).
 *
 * @param gitlabLinked 그 계정으로 한 번이라도 로그인해 GitLab 사용자 번호가 묶였는지
 */
public record UserResponse(
		long id,
		String gitlabUsername,
		String displayName,
		Role role,
		boolean enabled,
		boolean gitlabLinked,
		OffsetDateTime createdAt) {

	static UserResponse from(AppUser user) {
		return new UserResponse(user.getId(), user.getGitlabUsername(), user.getDisplayName(), user.getRole(),
				user.isEnabled(), user.getGitlabUserId() != null, kst(user.getCreatedAt()));
	}

}
