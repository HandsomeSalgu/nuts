package com.a201.backend.robot;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Instant;
import java.util.List;

import org.junit.jupiter.api.Test;

import com.a201.backend.robot.RobotStateStore.RobotSnapshot;

/** 로봇 최신값. retain 으로 다시 받은 값은 마지막 수신 시각을 바꾸지 않는다 (API 8.1 last_seen_at). */
class RobotStateStoreTest {

	private static final Instant SEEN = Instant.parse("2026-10-30T01:00:00Z");

	private final RobotStateStore store = new RobotStateStore();

	@Test
	void retainedReplayKeepsLastSeenTime() {
		store.updateConnection("mm-01", "ONLINE", SEEN);
		store.updateState("mm-01", state("IDLE"), SEEN);

		// 서버가 다시 붙어 retain 된 값을 받는다 (몇 시간 전에 끊긴 로봇이어도 방금 본 것처럼 보이면 안 된다)
		store.updateConnection("mm-01", "CONNECTIONBROKEN", null);
		store.updateState("mm-01", state("AUTO"), null);

		RobotSnapshot snapshot = store.get("mm-01").orElseThrow();
		assertThat(snapshot.lastSeenAt()).isEqualTo(SEEN);
		assertThat(snapshot.connected()).isFalse();
		assertThat(snapshot.state().mode()).isEqualTo("AUTO");
	}

	@Test
	void retainedValueOfNeverSeenRobotHasNoLastSeenTime() {
		store.updateState("mm-01", state("IDLE"), null);

		assertThat(store.get("mm-01").orElseThrow().lastSeenAt()).isNull();
	}

	private static RobotState state(String mode) {
		return new RobotState("mm-01", 1L, mode, null, null, null, null, null, null, null, List.of(), List.of(),
				List.of(), null);
	}

}
