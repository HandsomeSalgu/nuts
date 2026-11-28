package com.a201.backend.auth;

import java.time.Instant;
import java.util.Locale;
import java.util.Objects;
import java.util.regex.Pattern;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

/**
 * 운영자·관리자 계정 (ERD 5.3). GitLab 으로 로그인하므로 비밀번호가 없다 (API 9.1, A-20).
 * 관리자가 GitLab username 으로 등록하고, 첫 로그인 때 GitLab 사용자 번호를 묶는다.
 */
@Entity
@Table(name = "app_user")
public class AppUser {

	public static final int USERNAME_MAX_LENGTH = 255;

	public static final int DISPLAY_NAME_MAX_LENGTH = 50;

	/** GitLab username 에 쓸 수 있는 글자 (API 9.4). 앞뒤 공백을 지우고 소문자로 바꾼 뒤 본다 */
	public static final String USERNAME_REGEX = "[a-z0-9._-]+";

	private static final Pattern USERNAME = Pattern.compile(USERNAME_REGEX);

	@Id
	@GeneratedValue(strategy = GenerationType.IDENTITY)
	private Long id;

	@Column(nullable = false)
	private String gitlabUsername;

	private Long gitlabUserId;

	@Column(nullable = false)
	private String displayName;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private Role role;

	@Column(nullable = false)
	private boolean enabled;

	@Column(nullable = false)
	private Instant createdAt;

	protected AppUser() {
	}

	AppUser(String gitlabUsername, String displayName, Role role, Instant createdAt) {
		this.gitlabUsername = normalizeUsername(gitlabUsername);
		this.displayName = Objects.requireNonNull(displayName);
		this.role = Objects.requireNonNull(role);
		this.enabled = true;
		this.createdAt = Objects.requireNonNull(createdAt);
	}

	/**
	 * 앞뒤 공백을 지우고 소문자로 바꾼다. GitLab username 은 대소문자를 가리지 않는다.
	 *
	 * @throws IllegalArgumentException 쓸 수 없는 글자가 있거나 너무 길다
	 */
	public static String normalizeUsername(String username) {
		String normalized = username == null ? "" : username.strip().toLowerCase(Locale.ROOT);
		if (normalized.length() > USERNAME_MAX_LENGTH || !USERNAME.matcher(normalized).matches()) {
			throw new IllegalArgumentException("GitLab username 형식이 아니다: " + username);
		}
		return normalized;
	}

	boolean isActiveAdmin() {
		return enabled && role == Role.ADMIN;
	}

	/** 첫 로그인 때 GitLab 사용자 번호를 묶는다 */
	void linkGitLab(long gitlabUserId) {
		this.gitlabUserId = gitlabUserId;
	}

	/** GitLab 에서 username 을 바꿨을 때 따라 바꾼다 */
	void renameGitLab(String gitlabUsername) {
		this.gitlabUsername = normalizeUsername(gitlabUsername);
	}

	void changeDisplayName(String displayName) {
		this.displayName = Objects.requireNonNull(displayName);
	}

	void changeRole(Role role) {
		this.role = Objects.requireNonNull(role);
	}

	void changeEnabled(boolean enabled) {
		this.enabled = enabled;
	}

	public Long getId() {
		return id;
	}

	public String getGitlabUsername() {
		return gitlabUsername;
	}

	public Long getGitlabUserId() {
		return gitlabUserId;
	}

	public String getDisplayName() {
		return displayName;
	}

	public Role getRole() {
		return role;
	}

	public boolean isEnabled() {
		return enabled;
	}

	public Instant getCreatedAt() {
		return createdAt;
	}

}
