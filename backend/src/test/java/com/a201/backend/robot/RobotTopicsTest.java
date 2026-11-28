package com.a201.backend.robot;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.NullAndEmptySource;
import org.junit.jupiter.params.provider.ValueSource;

/** 설정한 로봇 ID 검사 (통신 규격 2장). */
class RobotTopicsTest {

	@ParameterizedTest
	@ValueSource(strings = { "mm-01", "sim-01", "mock-01" })
	void acceptsRobotIds(String robotId) {
		assertThat(RobotTopics.requireRobotId(robotId)).isEqualTo(robotId);
		assertThat(RobotTopics.order(robotId)).isEqualTo("mm/v1/" + robotId + "/order");
	}

	@ParameterizedTest
	@NullAndEmptySource
	@ValueSource(strings = { " ", "mm-01 ", "mm 01", "mm/01", "+", "#", "server", "equipment" })
	void rejectsIdsThatBreakTopics(String robotId) {
		assertThatThrownBy(() -> RobotTopics.requireRobotId(robotId)).isInstanceOf(IllegalStateException.class)
			.hasMessageContaining("ROBOT_ID");
	}

}
