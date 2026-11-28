package com.a201.backend.auth;

import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.stereotype.Component;
import org.springframework.util.StringUtils;

/** 서버가 뜰 때 활성 관리자가 없으면 .env 의 GitLab username 으로 관리자를 만든다 (API 9.1, A-18). */
@Component
class InitialAdmin implements ApplicationRunner {

	private final AuthProperties auth;

	private final UserService users;

	InitialAdmin(AuthProperties auth, UserService users) {
		this.auth = auth;
		this.users = users;
	}

	@Override
	public void run(ApplicationArguments args) {
		if (StringUtils.hasText(auth.initialAdminGitlabUsername())) {
			users.ensureInitialAdmin(auth.initialAdminGitlabUsername());
		}
	}

}
