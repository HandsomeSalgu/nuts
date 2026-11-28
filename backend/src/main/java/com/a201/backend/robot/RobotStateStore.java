package com.a201.backend.robot;

import java.time.Instant;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;

import org.springframework.stereotype.Component;

/**
 * 로봇의 최신 연결 상태와 {@code state} 를 메모리에 둔다 (ERD 7장: 실시간 상태는 DB 에 두지 않는다).
 * 서버가 다시 붙으면 retain 된 connection·state 를 바로 다시 받는다 (통신 규격 3장).
 * 연결 기록(robot_event)은 {@link RobotEventLogService} 가 DB 에 남긴다.
 * 로봇이 다시 연결되면 새 state 를 받을 때까지 그 전 state 를 낡은 것으로 표시한다 (재시작한 로봇은 지시를 잃었을 수 있다).
 * 연결 상태와 state 는 {@link RobotLink} 의 MQTT 콜백 스레드 하나에서만 바꾼다. 마지막 수신 시각은 telemetry 를 받는
 * {@link RobotTelemetryLink} 도 바꾸므로, 두 스레드가 엇갈려도 뒤로 가지 않게 늦은 시각만 남긴다.
 */
@Component
public class RobotStateStore {

	/** 로봇이 보낸 연결 상태 (통신 규격 4.1) */
	static final String ONLINE = "ONLINE";

	private final Map<String, RobotSnapshot> robots = new ConcurrentHashMap<>();

	public Optional<RobotSnapshot> get(String robotId) {
		return Optional.ofNullable(robots.get(robotId));
	}

	/**
	 * @param seenAt 받은 시각. 서버가 다시 구독해서 retain 된 값을 받은 것이면 null 이고, 마지막 수신 시각을 바꾸지 않는다
	 * @return 연결 상태가 바뀌었으면 true. retain 으로 같은 값을 다시 받으면 false
	 */
	boolean updateConnection(String robotId, String connectionState, Instant seenAt) {
		RobotSnapshot previous = robots.get(robotId);
		boolean changed = previous == null || !connectionState.equals(previous.connectionState());
		boolean cameOnline = changed && ONLINE.equals(connectionState);
		robots.compute(robotId, (id, snapshot) -> new RobotSnapshot(id, connectionState, lastSeen(snapshot, seenAt),
				snapshot == null ? null : snapshot.state(), cameOnline || snapshot != null && snapshot.stateStale()));
		return changed;
	}

	/**
	 * @param seenAt 받은 시각. retain 된 값을 다시 받은 것이면 null ({@link #updateConnection} 과 같다)
	 * @return 바로 전에 받은 state. 처음이면 null
	 */
	RobotState updateState(String robotId, RobotState state, Instant seenAt) {
		RobotSnapshot previous = robots.get(robotId);
		robots.compute(robotId, (id, snapshot) -> new RobotSnapshot(id,
				snapshot == null ? null : snapshot.connectionState(), lastSeen(snapshot, seenAt), state, false));
		return previous == null ? null : previous.state();
	}

	/** 이벤트·telemetry 를 받았을 때 마지막 수신 시각만 바꾼다 */
	void touch(String robotId, Instant receivedAt) {
		robots.compute(robotId, (id, snapshot) -> snapshot == null ? new RobotSnapshot(id, null, receivedAt, null, false)
				: new RobotSnapshot(id, snapshot.connectionState(), lastSeen(snapshot, receivedAt), snapshot.state(),
						snapshot.stateStale()));
	}

	/**
	 * retain 된 값은 서버가 다시 구독할 때 오므로 로봇이 보낸 시각이 아니다. 마지막 수신 시각을 그대로 둔다.
	 * 두 콜백 스레드가 엇갈려 이른 시각이 늦게 들어오면 늦은 시각을 남긴다.
	 */
	private static Instant lastSeen(RobotSnapshot snapshot, Instant seenAt) {
		Instant previous = snapshot == null ? null : snapshot.lastSeenAt();
		if (seenAt == null) {
			return previous;
		}
		return previous != null && previous.isAfter(seenAt) ? previous : seenAt;
	}

	/** 테스트가 로봇을 처음 보는 상태로 되돌린다 */
	void clear() {
		robots.clear();
	}

	/**
	 * 로봇 1대의 최신값.
	 *
	 * @param connectionState 로봇이 보낸 마지막 연결 상태 (ONLINE, OFFLINE, CONNECTIONBROKEN). 받은 적 없으면 null
	 * @param lastSeenAt      로봇 메시지를 마지막으로 받은 서버 시각. retain 된 값을 다시 받은 것은 넣지 않는다
	 * @param state           마지막 state. 받은 적 없으면 null
	 * @param stateStale      로봇이 ONLINE 이 된 뒤 아직 새 state 를 받지 못했다. 그 전 state 는 지금 로봇의 모습이 아닐 수 있다
	 *                        (서버가 시작해 처음 ONLINE 을 받았을 때도 같다)
	 */
	public record RobotSnapshot(String robotId, String connectionState, Instant lastSeenAt, RobotState state,
			boolean stateStale) {

		public boolean connected() {
			return ONLINE.equals(connectionState);
		}

	}

}
