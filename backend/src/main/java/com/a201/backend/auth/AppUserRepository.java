package com.a201.backend.auth;

import java.util.List;
import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Lock;
import org.springframework.data.jpa.repository.Query;

import jakarta.persistence.LockModeType;

interface AppUserRepository extends JpaRepository<AppUser, Long> {

	Optional<AppUser> findByGitlabUserId(long gitlabUserId);

	Optional<AppUser> findByGitlabUsername(String gitlabUsername);

	boolean existsByGitlabUsername(String gitlabUsername);

	List<AppUser> findAllByOrderByIdAsc();

	boolean existsByRoleAndEnabledTrue(Role role);

	/**
	 * 활성 관리자를 잠그고 읽는다. 관리자 둘이 서로를 동시에 끄더라도 마지막 관리자가 남게 한다 (API 9.4 LAST_ADMIN).
	 */
	@Lock(LockModeType.PESSIMISTIC_WRITE)
	@Query("select u from AppUser u where u.role = com.a201.backend.auth.Role.ADMIN and u.enabled = true order by u.id")
	List<AppUser> lockActiveAdmins();

}
