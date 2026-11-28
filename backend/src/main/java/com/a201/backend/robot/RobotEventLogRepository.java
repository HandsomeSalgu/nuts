package com.a201.backend.robot;

import java.util.Collection;
import java.util.Optional;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.JpaSpecificationExecutor;

interface RobotEventLogRepository
		extends JpaRepository<RobotEventLog, Long>, JpaSpecificationExecutor<RobotEventLog> {

	/** 그 로봇의 마지막 기록 중 이 종류인 것 (연결 기록의 retain 중복을 거를 때) */
	Optional<RobotEventLog> findFirstByRobotIdAndTypeInOrderByIdDesc(String robotId,
			Collection<RobotEventLogType> types);

}
