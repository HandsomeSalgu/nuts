package com.a201.backend.auth;

public class UserNotFoundException extends RuntimeException {

	public UserNotFoundException(long userId) {
		super("계정 " + userId + " 이 없다");
	}

}
