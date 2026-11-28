package com.a201.backend.auth.api;

import java.net.URI;
import java.util.List;

import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import com.a201.backend.auth.AppUser;
import com.a201.backend.auth.Role;
import com.a201.backend.auth.UserService;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/** 계정 관리 (API 9.4). 관리자만 부른다 (SecurityConfig). 계정은 지우지 않고 끈다. */
@RestController
@RequestMapping("/api/users")
class UserController {

	private final UserService users;

	UserController(UserService users) {
		this.users = users;
	}

	/** 계정 수가 적어 나눠 받지 않는다 */
	@GetMapping
	Items list() {
		return new Items(users.list().stream().map(UserResponse::from).toList());
	}

	@PostMapping
	ResponseEntity<UserResponse> register(@Valid @RequestBody CreateUserRequest request) {
		AppUser user = users.register(request.gitlabUsername(), request.displayName(), request.role());
		return ResponseEntity.created(URI.create("/api/users/" + user.getId())).body(UserResponse.from(user));
	}

	/** 빠지거나 null 인 값은 바꾸지 않는다 */
	@PatchMapping("/{userId}")
	UserResponse update(@PathVariable long userId, @Valid @RequestBody UpdateUserRequest request) {
		return UserResponse.from(users.update(userId, request.displayName(), request.role(), request.enabled()));
	}

	record Items(List<UserResponse> items) {

	}

	/**
	 * @param gitlabUsername 앞뒤 공백을 지우고 소문자로 바꿔 저장한다. GitLab username 에 쓸 수 있는 글자만 받는다
	 */
	record CreateUserRequest(
			@NotBlank @Size(max = AppUser.USERNAME_MAX_LENGTH) @Pattern(regexp = "\\s*[A-Za-z0-9._-]+\\s*",
					message = "영문·숫자·.·-·_ 만 쓸 수 있다") String gitlabUsername,
			@NotBlank @Size(max = AppUser.DISPLAY_NAME_MAX_LENGTH) String displayName,
			@NotNull Role role) {

	}

	record UpdateUserRequest(
			@Size(min = 1, max = AppUser.DISPLAY_NAME_MAX_LENGTH) String displayName,
			Role role,
			Boolean enabled) {

	}

}
