package com.a201.backend.auth;

import java.time.Clock;
import java.util.List;
import java.util.Optional;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.a201.backend.auth.LoginRejectedException.Reason;

/** 계정 관리(API 9.4)와 로그인할 계정 찾기(API 9.1). */
@Service
public class UserService {

	private static final Logger log = LoggerFactory.getLogger(UserService.class);

	private final AppUserRepository users;

	private final Clock clock;

	UserService(AppUserRepository users, Clock clock) {
		this.users = users;
		this.clock = clock;
	}

	@Transactional(readOnly = true)
	public List<AppUser> list() {
		return users.findAllByOrderByIdAsc();
	}

	/** 요청마다 역할과 사용 여부를 다시 읽는다 (API 9.1). 없거나 꺼진 계정이면 비어 있다 */
	@Transactional(readOnly = true)
	public Optional<AppUser> activeAccount(long userId) {
		return users.findById(userId).filter(AppUser::isEnabled);
	}

	/**
	 * GitLab username 으로 계정을 등록한다. 그 사람이 처음 로그인할 때 GitLab 사용자 번호가 묶인다.
	 *
	 * @param gitlabUsername 앞뒤 공백을 지우고 소문자로 바꿔 저장한다. 형식은 요청에서 검사한다
	 */
	@Transactional
	public AppUser register(String gitlabUsername, String displayName, Role role) {
		String username = AppUser.normalizeUsername(gitlabUsername);
		if (users.existsByGitlabUsername(username)) {
			throw usernameTaken(username);
		}
		try {
			return users.saveAndFlush(new AppUser(username, displayName, role, clock.instant()));
		}
		catch (DataIntegrityViolationException e) {
			// 같은 username 을 동시에 등록했다 (app_user_gitlab_username_uk)
			throw usernameTaken(username);
		}
	}

	/**
	 * 이름·역할·사용 여부를 바꾼다. null 인 값은 그대로 둔다.
	 * 마지막 남은 활성 관리자를 끄거나 운영자로 바꾸면 LAST_ADMIN 이다.
	 */
	@Transactional
	public AppUser update(long userId, String displayName, Role role, Boolean enabled) {
		List<AppUser> activeAdmins = users.lockActiveAdmins();
		AppUser user = users.findById(userId).orElseThrow(() -> new UserNotFoundException(userId));
		boolean wasActiveAdmin = user.isActiveAdmin();
		if (displayName != null) {
			user.changeDisplayName(displayName);
		}
		if (role != null) {
			user.changeRole(role);
		}
		if (enabled != null) {
			user.changeEnabled(enabled);
		}
		if (wasActiveAdmin && !user.isActiveAdmin() && activeAdmins.size() <= 1) {
			throw new UserConflictException(UserConflictException.Reason.LAST_ADMIN,
					"마지막 남은 활성 관리자는 끄거나 운영자로 바꿀 수 없다");
		}
		return user;
	}

	/**
	 * GitLab 로그인을 마친 사용자의 계정을 찾는다 (API 9.1).
	 * GitLab 사용자 번호로 먼저 찾고, 없으면 아직 번호가 묶이지 않은 같은 username 계정에 번호를 묶는다.
	 * GitLab 에서 username 을 바꿨으면 저장된 username 도 따라 바꾼다 (다른 계정이 쓰고 있으면 그대로 둔다).
	 *
	 * @throws LoginRejectedException 등록되지 않았거나 꺼진 계정
	 */
	@Transactional
	public AppUser loginWithGitLab(long gitlabUserId, String gitlabUsername) {
		String username;
		try {
			username = AppUser.normalizeUsername(gitlabUsername);
		}
		catch (IllegalArgumentException e) {
			throw notRegistered(gitlabUsername);
		}
		AppUser user = users.findByGitlabUserId(gitlabUserId).orElse(null);
		if (user == null) {
			// 번호가 이미 묶인 계정은 같은 username 을 가진 다른 GitLab 사용자가 가져갈 수 없다
			user = users.findByGitlabUsername(username)
				.filter(candidate -> candidate.getGitlabUserId() == null)
				.orElseThrow(() -> notRegistered(username));
			user.linkGitLab(gitlabUserId);
		}
		checkEnabled(user);
		if (!user.getGitlabUsername().equals(username) && !users.existsByGitlabUsername(username)) {
			user.renameGitLab(username);
		}
		return user;
	}

	/**
	 * 개발용 로그인 (API 9.1, 로컬·테스트에서만 켠다). 등록된 활성 계정을 username 으로 찾는다.
	 *
	 * @throws LoginRejectedException 등록되지 않았거나 꺼진 계정
	 */
	@Transactional(readOnly = true)
	public AppUser loginForDev(String gitlabUsername) {
		String username;
		try {
			username = AppUser.normalizeUsername(gitlabUsername);
		}
		catch (IllegalArgumentException e) {
			throw notRegistered(gitlabUsername);
		}
		AppUser user = users.findByGitlabUsername(username).orElseThrow(() -> notRegistered(username));
		checkEnabled(user);
		return user;
	}

	/**
	 * 활성 관리자가 하나도 없으면 이 username 으로 관리자를 만든다 (API 9.1, A-18).
	 * 같은 username 계정이 있으면 관리자로 바꾸고 켠다. 활성 관리자가 있으면 아무것도 하지 않는다.
	 */
	@Transactional
	public void ensureInitialAdmin(String gitlabUsername) {
		if (!users.lockActiveAdmins().isEmpty()) {
			return;
		}
		String username = AppUser.normalizeUsername(gitlabUsername);
		AppUser user = users.findByGitlabUsername(username)
			.orElseGet(() -> users.save(new AppUser(username, username, Role.ADMIN, clock.instant())));
		user.changeRole(Role.ADMIN);
		user.changeEnabled(true);
		log.info("활성 관리자가 없어 초기 관리자를 정했다: {}", username);
	}

	private static void checkEnabled(AppUser user) {
		if (!user.isEnabled()) {
			throw new LoginRejectedException(Reason.ACCOUNT_DISABLED,
					"꺼진 계정이다: " + user.getGitlabUsername());
		}
	}

	private static LoginRejectedException notRegistered(String username) {
		return new LoginRejectedException(Reason.NOT_REGISTERED, "등록되지 않은 GitLab 계정이다: " + username);
	}

	private static UserConflictException usernameTaken(String username) {
		return new UserConflictException(UserConflictException.Reason.GITLAB_USERNAME_TAKEN,
				"이미 등록된 GitLab username 이다: " + username);
	}

}
