package com.a201.backend.robot;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicLong;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Component;

import com.a201.backend.robot.RobotMessages.Teleop;
import com.a201.backend.robot.RobotMessages.TeleopLocate;
import com.a201.backend.robot.RobotState.ActionState;
import com.a201.backend.robot.RobotStateStore.RobotSnapshot;
import com.a201.backend.task.TaskService;

import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;

/**
 * 원격 조작 세션과 명령 중계 (원격 조작 규격 v0.7, API 8.6·10.4). 로봇마다 세션 하나를 메모리에 둔다.
 * <ul>
 * <li>시작·끝: teleopStart·teleopEnd(params.sessionId)를 보내고 로봇 state 의 actionStates 로 결과를 기다린다.</li>
 * <li>명령: 세션을 연 운영자가 처음 명령을 보낸 /ws/teleop 연결에 세션을 묶는다. 그 연결의 명령만 받아 값을 확인하고
 * seq·ts 를 붙여 바로 보낸다. 스스로 반복하거나 빈 곳을 채워 보내지 않는다 (원격 조작 규격 2장 "서버는 중계만").</li>
 * <li>세션을 묶은 연결이 닫히면 바로 teleopEnd 를 보낸다 (원격 조작 규격 7장).</li>
 * <li>로봇이 스스로 세션을 끝내면(명령 끊김·서버 끊김) state 의 teleop 이 사라진 것을 보고 서버 쪽 세션도 지운다.</li>
 * </ul>
 * ⚠️ 로봇 팔을 움직이는 명령의 중계라 사람 리뷰 대상이다. 팔이 멈추는 것은 로봇이 명령 끊김(T_hold)으로 스스로 한다.
 */
@Component
public class TeleopSessions {

	static final String START = "teleopStart";

	static final String END = "teleopEnd";

	/** 이 클래스가 확인하는 즉시 명령. 작업 조작({@link InstantActionCheck})은 이것을 건너뛴다 */
	static final Set<String> ACTION_TYPES = Set.of(START, END);

	/** 실물은 첫 시작 때 팔 토크·제어기를 켜는 데 4초까지 걸린다 (원격 조작 규격 6장) */
	static final Duration START_TIMEOUT = Duration.ofSeconds(8);

	static final Duration END_TIMEOUT = Duration.ofSeconds(5);

	/** 로봇은 1초 안에 답한다 (원격 조작 규격 4.6) */
	static final Duration LOCATE_TIMEOUT = Duration.ofSeconds(2);

	/** 이보다 빨리 다시 온 명령은 버린다. 화면은 50ms 마다 보낸다 (API 10.4, 50Hz 초과) */
	static final Duration MIN_COMMAND_INTERVAL = Duration.ofMillis(15);

	/** 관절 1~4 (원격 조작 규격 4.2). 5번(wrist_roll)은 spindle 로만 움직인다 */
	public static final List<String> JOINTS = List.of("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex");

	static final List<String> TCP_AXES = List.of("x", "y", "z", "pitch");

	static final List<String> POINT_AXES = List.of("x", "y", "z");

	/** 터치 이동 점 좌표의 상한 [m]. 팔이 닿는 거리(약 0.4 m)보다 넉넉한 형식 확인용 값이다 */
	static final double MAX_POINT = 1.0;

	private static final String FINISHED = "FINISHED";

	private static final String FAILED = "FAILED";

	private static final Logger log = LoggerFactory.getLogger(TeleopSessions.class);

	private final RobotStateStore store;

	private final RobotPublisher publisher;

	private final TaskService taskService;

	private final Clock clock;

	/** 로봇 → 세션 */
	private final Map<String, Session> sessions = new ConcurrentHashMap<>();

	/** 보낸 teleopStart·teleopEnd 의 actionId → 결과 */
	private final Map<String, CompletableFuture<ActionState>> pendingActions = new ConcurrentHashMap<>();

	/** 보낸 터치 위치 요청의 requestId → 로봇 답 */
	private final Map<String, CompletableFuture<JsonNode>> pendingLocates = new ConcurrentHashMap<>();

	private final AtomicLong ids = new AtomicLong();

	private volatile Duration startTimeout = START_TIMEOUT;

	private volatile Duration endTimeout = END_TIMEOUT;

	private volatile Duration locateTimeout = LOCATE_TIMEOUT;

	TeleopSessions(RobotStateStore store, RobotPublisher publisher, TaskService taskService, Clock clock) {
		this.store = store;
		this.publisher = publisher;
		this.taskService = taskService;
		this.clock = clock;
	}

	/**
	 * 세션을 연다 (API 8.6). 같은 세션이 이미 열려 있으면 그대로 성공이다.
	 *
	 * @throws TeleopException ROBOT_OFFLINE, ROBOT_BUSY, TELEOP_ACTIVE, TELEOP_REJECTED, ROBOT_NO_RESPONSE
	 */
	public void start(String robotId, String sessionId, long userId) {
		requireOnline(robotId);
		if (taskService.findInProgress(robotId).isPresent()) {
			throw new TeleopException(TeleopException.Reason.ROBOT_BUSY, "로봇 " + robotId + " 에 진행 중인 작업이 있다");
		}
		Session fresh = new Session(robotId, sessionId, userId);
		Session current = sessions.putIfAbsent(robotId, fresh);
		if (current != null) {
			if (!current.sessionId.equals(sessionId)) {
				throw new TeleopException(TeleopException.Reason.TELEOP_ACTIVE,
						"로봇 " + robotId + " 에 다른 원격 조작 세션 " + current.sessionId + " 이 열려 있다");
			}
			awaitStarted(current);
			return;
		}
		try {
			ActionState result = send(robotId, START, sessionId, startTimeout);
			if (result == null) {
				// 로봇이 늦게 받아들였을 수 있어 끝을 보내 둔다. 로봇은 세션이 없으면 거절만 한다
				send(robotId, END, sessionId, null);
				throw new TeleopException(TeleopException.Reason.ROBOT_NO_RESPONSE,
						"로봇 " + robotId + " 이 " + startTimeout.toSeconds() + "초 안에 원격 조작 시작에 답하지 않았다");
			}
			if (!FINISHED.equals(result.status())) {
				throw new TeleopException(TeleopException.Reason.TELEOP_REJECTED,
						"로봇 " + robotId + " 이 원격 조작 시작을 거절했다: " + result.reason(), result.reason());
			}
			fresh.started.complete(null);
			log.info("로봇 {} 원격 조작 세션 {} 를 열었다 (운영자 {})", robotId, sessionId, userId);
		}
		catch (TeleopException e) {
			sessions.remove(robotId, fresh);
			fresh.started.completeExceptionally(e);
			throw e;
		}
	}

	/**
	 * 세션을 닫는다 (API 8.6). 열린 세션이 있으면 teleopEnd 를 보내고 정한 시간까지 기다린다.
	 * 로봇이 답하지 않아도 서버 쪽 세션은 닫는다. 로봇은 명령이 끊겨 스스로 멈추고 T_session 뒤 세션을 끝낸다.
	 */
	public void end(String robotId) {
		Session session = sessions.remove(robotId);
		if (session == null) {
			return;
		}
		ActionState result = send(robotId, END, session.sessionId, endTimeout);
		log.info("로봇 {} 원격 조작 세션 {} 를 닫았다 (로봇 답: {})", robotId, session.sessionId,
				result == null ? "없음" : result.status() + (result.reason() == null ? "" : " " + result.reason()));
	}

	/**
	 * 화면 명령 하나를 로봇에 보낸다 (API 10.4). 세션을 연 운영자의 연결이고 값이 범위 안일 때만 보낸다.
	 * 처음 받아들인 명령의 연결에 세션을 묶는다.
	 *
	 * @param connectionId /ws/teleop 연결 ID
	 * @return 보냈으면 true. 버렸으면 false
	 */
	public boolean command(String robotId, long userId, String connectionId, TeleopCommand command) {
		Session session = sessions.get(robotId);
		if (session == null || command == null || !session.isOpen() || session.userId != userId
				|| !session.sessionId.equals(command.sessionId())) {
			return false;
		}
		Optional<Normalized> normalized = normalize(command);
		if (normalized.isEmpty()) {
			return false;
		}
		Teleop message;
		synchronized (session) {
			if (session.connectionId == null) {
				session.connectionId = connectionId;
			}
			else if (!session.connectionId.equals(connectionId)) {
				return false;
			}
			Instant now = clock.instant();
			if (session.lastCommand != null && !now.isBefore(session.lastCommand)
					&& now.isBefore(session.lastCommand.plus(MIN_COMMAND_INTERVAL))) {
				return false;
			}
			session.lastCommand = now;
			Normalized value = normalized.get();
			message = new Teleop(RobotMessages.SCHEMA_VERSION, now.toEpochMilli(), robotId, session.sessionId,
					++session.seq, value.space(), value.joint(), value.tcp(), value.point(), value.speed(),
					value.spindle());
		}
		return publisher.publishTeleop(robotId, message);
	}

	/**
	 * /ws/teleop 연결이 닫혔다. 그 연결에 묶인 세션은 바로 teleopEnd 를 보내고 지운다 (원격 조작 규격 7장).
	 * 연결 콜백 스레드를 막지 않게 결과는 기다리지 않는다.
	 */
	public void connectionClosed(String connectionId) {
		sessions.values()
			.stream()
			.filter(session -> connectionId.equals(session.boundConnection()))
			.forEach(session -> {
				if (sessions.remove(session.robotId, session)) {
					log.info("로봇 {} 원격 조작 세션 {} 의 화면 연결이 닫혀 세션을 끝낸다", session.robotId, session.sessionId);
					try {
						send(session.robotId, END, session.sessionId, null);
					}
					catch (TeleopException e) {
						log.warn("로봇 {} 에 원격 조작 끝을 보내지 못했다: {}", session.robotId, e.getMessage());
					}
				}
			});
	}

	/**
	 * 손목 영상 화소 → 점 (API 8.6, 원격 조작 규격 4.6). 팔은 움직이지 않고 세션이 없어도 된다.
	 *
	 * @throws TeleopException ROBOT_OFFLINE, ROBOT_NO_RESPONSE
	 */
	public TeleopLocateResult locate(String robotId, double u, double v) {
		requireOnline(robotId);
		String requestId = nextId("loc");
		CompletableFuture<JsonNode> answer = new CompletableFuture<>();
		pendingLocates.put(requestId, answer);
		try {
			if (!publisher.publishTeleopLocate(robotId,
					new TeleopLocate(RobotMessages.SCHEMA_VERSION, clock.millis(), robotId, requestId, u, v))) {
				throw new TeleopException(TeleopException.Reason.ROBOT_OFFLINE, "서버가 브로커에 붙어 있지 않아 로봇에 묻지 못했다");
			}
			JsonNode data = answer.get(locateTimeout.toMillis(), TimeUnit.MILLISECONDS);
			return RobotMessages.JSON.treeToValue(data, TeleopLocateResult.class);
		}
		catch (TimeoutException | ExecutionException e) {
			throw new TeleopException(TeleopException.Reason.ROBOT_NO_RESPONSE,
					"로봇 " + robotId + " 이 " + locateTimeout.toSeconds() + "초 안에 터치 위치에 답하지 않았다");
		}
		catch (InterruptedException e) {
			Thread.currentThread().interrupt();
			throw new TeleopException(TeleopException.Reason.ROBOT_NO_RESPONSE, "터치 위치를 기다리다 멈췄다");
		}
		catch (JacksonException e) {
			throw new InvalidRobotMessageException("로봇의 터치 위치 답을 읽지 못했다: " + e.getOriginalMessage(), e);
		}
		finally {
			pendingLocates.remove(requestId);
		}
	}

	/** 지금 열린 세션 */
	public Optional<String> sessionOf(String robotId) {
		return Optional.ofNullable(sessions.get(robotId)).filter(Session::isOpen).map(session -> session.sessionId);
	}

	/** state 를 받을 때: 기다리는 즉시 명령의 결과를 넘기고, 로봇이 스스로 끝낸 세션을 지운다 */
	@EventListener
	void onState(RobotStateReceived received) {
		RobotState state = store.get(received.robotId()).map(RobotSnapshot::state).orElse(null);
		if (state == null) {
			return;
		}
		if (state.actionStates() != null) {
			for (ActionState action : state.actionStates()) {
				if (action != null && action.actionId() != null
						&& (FINISHED.equals(action.status()) || FAILED.equals(action.status()))) {
					CompletableFuture<ActionState> waiting = pendingActions.get(action.actionId());
					if (waiting != null) {
						waiting.complete(action);
					}
				}
			}
		}
		Session session = sessions.get(received.robotId());
		if (session == null || !session.isOpen()) {
			return;
		}
		boolean onRobot = state.teleop() != null && session.sessionId.equals(state.teleop().sessionId());
		if (onRobot) {
			session.seenOnRobot = true;
		}
		else if (session.seenOnRobot && sessions.remove(received.robotId(), session)) {
			log.info("로봇 {} 이 원격 조작 세션 {} 를 스스로 끝냈다 (mode {})", received.robotId(), session.sessionId,
					state.mode());
		}
	}

	/** 로봇이 끊기면 세션을 지운다. 로봇은 서버 끊김(SERVER_LOST)이나 명령 끊김으로 스스로 멈춘다 */
	@EventListener
	void onLink(RobotLinkChanged changed) {
		boolean connected = store.get(changed.robotId()).map(RobotSnapshot::connected).orElse(false);
		if (!connected) {
			Session session = sessions.remove(changed.robotId());
			if (session != null) {
				log.info("로봇 {} 연결이 끊겨 원격 조작 세션 {} 를 지운다", changed.robotId(), session.sessionId);
			}
		}
	}

	/** 터치 위치 답을 기다리던 요청에 넘긴다. 늦게 온 답(기다리는 요청이 없음)은 버린다 */
	@EventListener
	void onTeleopTelemetry(RobotTeleopTelemetryReceived received) {
		if (!"locate".equals(received.kind())) {
			return;
		}
		JsonNode requestId = received.data().get("requestId");
		CompletableFuture<JsonNode> waiting = requestId == null || requestId.isNull() ? null
				: pendingLocates.get(requestId.asString());
		if (waiting != null) {
			waiting.complete(received.data());
		}
		else {
			log.debug("기다리지 않는 터치 위치 답을 버렸다: {}", received.data());
		}
	}

	/**
	 * 화면 명령을 규격 4.2 의 값으로 고친다. 범위 밖 값, 모르는 관절·축, 숫자가 아닌 값이면 비어 있다.
	 * space 에 맞는 칸만 남긴다. 빠진 관절·축은 0 으로 채운다 (규격 4.2 "빠진 관절은 0").
	 */
	static Optional<Normalized> normalize(TeleopCommand command) {
		int spindle = command.spindle() == null ? 0 : command.spindle();
		if (spindle < -1 || spindle > 1 || command.space() == null) {
			return Optional.empty();
		}
		return switch (command.space()) {
			case "JOINT" -> ratios(command.joint(), JOINTS)
				.map(joint -> new Normalized("JOINT", joint, null, null, null, spindle));
			case "TCP" -> ratios(command.tcp(), TCP_AXES).map(tcp -> new Normalized("TCP", null, tcp, null, null, spindle));
			case "POINT" -> point(command.point(), command.speed())
				.map(point -> new Normalized("POINT", null, null, point, command.speed(), spindle));
			default -> Optional.empty();
		};
	}

	/** 비율 -1~1. 빠진 이름은 0, 모르는 이름이 있으면 비어 있다. 이름 순서는 names 순서다 */
	private static Optional<Map<String, Double>> ratios(Map<String, Double> values, List<String> names) {
		Map<String, Double> given = values == null ? Map.of() : values;
		if (!names.containsAll(given.keySet())) {
			return Optional.empty();
		}
		Map<String, Double> filled = new LinkedHashMap<>();
		for (String name : names) {
			Double value = given.containsKey(name) ? given.get(name) : Double.valueOf(0.0);
			if (value == null || !Double.isFinite(value) || value < -1.0 || value > 1.0) {
				return Optional.empty();
			}
			filled.put(name, value);
		}
		return Optional.of(java.util.Collections.unmodifiableMap(filled));
	}

	/** x, y, z 가 모두 있고 |값| ≤ {@link #MAX_POINT}, speed 0~1 */
	private static Optional<Map<String, Double>> point(Map<String, Double> point, Double speed) {
		if (point == null || speed == null || !Double.isFinite(speed) || speed < 0.0 || speed > 1.0
				|| !point.keySet().equals(Set.copyOf(POINT_AXES))) {
			return Optional.empty();
		}
		Map<String, Double> ordered = new LinkedHashMap<>();
		for (String axis : POINT_AXES) {
			Double value = point.get(axis);
			if (value == null || !Double.isFinite(value) || Math.abs(value) > MAX_POINT) {
				return Optional.empty();
			}
			ordered.put(axis, value);
		}
		return Optional.of(java.util.Collections.unmodifiableMap(ordered));
	}

	/**
	 * 즉시 명령을 보내고 결과를 기다린다.
	 *
	 * @param timeout null 이면 기다리지 않는다
	 * @return 로봇이 보낸 결과(FINISHED, FAILED). 기다리지 않거나 시간 안에 없으면 null
	 * @throws TeleopException 브로커에 붙어 있지 않아 보내지 못했으면 ROBOT_OFFLINE
	 */
	private ActionState send(String robotId, String actionType, String sessionId, Duration timeout) {
		String actionId = nextId("tp");
		CompletableFuture<ActionState> result = new CompletableFuture<>();
		if (timeout != null) {
			pendingActions.put(actionId, result);
		}
		try {
			if (!publisher.publishInstantAction(robotId, actionId, actionType, Map.of("sessionId", sessionId))) {
				throw new TeleopException(TeleopException.Reason.ROBOT_OFFLINE,
						"서버가 브로커에 붙어 있지 않아 " + actionType + " 를 보내지 못했다");
			}
			if (timeout == null) {
				return null;
			}
			return result.get(timeout.toMillis(), TimeUnit.MILLISECONDS);
		}
		catch (TimeoutException | ExecutionException e) {
			return null;
		}
		catch (InterruptedException e) {
			Thread.currentThread().interrupt();
			return null;
		}
		finally {
			pendingActions.remove(actionId);
		}
	}

	/** 같은 세션을 다른 요청이 열고 있으면 그 결과를 같이 쓴다 */
	private void awaitStarted(Session session) {
		try {
			session.started.get(startTimeout.toMillis(), TimeUnit.MILLISECONDS);
		}
		catch (ExecutionException e) {
			if (e.getCause() instanceof TeleopException teleop) {
				throw teleop;
			}
			throw new TeleopException(TeleopException.Reason.ROBOT_NO_RESPONSE, "원격 조작 시작이 끝나지 않았다");
		}
		catch (TimeoutException e) {
			throw new TeleopException(TeleopException.Reason.ROBOT_NO_RESPONSE, "원격 조작 시작이 끝나지 않았다");
		}
		catch (InterruptedException e) {
			Thread.currentThread().interrupt();
			throw new TeleopException(TeleopException.Reason.ROBOT_NO_RESPONSE, "원격 조작 시작을 기다리다 멈췄다");
		}
	}

	private void requireOnline(String robotId) {
		RobotSnapshot snapshot = store.get(robotId).orElse(null);
		if (snapshot == null || !snapshot.connected() || snapshot.state() == null || snapshot.stateStale()) {
			throw new TeleopException(TeleopException.Reason.ROBOT_OFFLINE, "로봇 " + robotId + " 이 연결되어 있지 않다");
		}
	}

	/**
	 * 서버가 다시 시작해도 겹치지 않게 시각을 넣는다. 로봇 state 의 actionStates 에 지난 실행의 결과가 남아 있을 수 있다
	 */
	private String nextId(String prefix) {
		return prefix + "-" + System.currentTimeMillis() + "-" + ids.incrementAndGet();
	}

	/** 테스트가 기다리는 시간을 줄인다 */
	void timeouts(Duration start, Duration end, Duration locate) {
		this.startTimeout = start;
		this.endTimeout = end;
		this.locateTimeout = locate;
	}

	/** 테스트가 세션을 처음 상태로 되돌린다 */
	void clear() {
		sessions.clear();
		pendingActions.clear();
		pendingLocates.clear();
	}

	/** 확인한 명령. space 에 맞는 칸만 있다 */
	record Normalized(String space, Map<String, Double> joint, Map<String, Double> tcp, Map<String, Double> point,
			Double speed, int spindle) {

	}

	/** 로봇 하나의 세션. connectionId·seq·lastCommand 는 이 객체를 잠그고 바꾼다 */
	private static final class Session {

		final String robotId;

		final String sessionId;

		final long userId;

		/** 로봇이 시작을 받아들이면 끝난다. 거절·응답 없음이면 그 예외로 끝난다 */
		final CompletableFuture<Void> started = new CompletableFuture<>();

		/** 세션을 묶은 /ws/teleop 연결. 처음 받아들인 명령의 연결이다 */
		String connectionId;

		long seq;

		Instant lastCommand;

		/** 로봇 state 에서 이 세션을 본 적이 있다. 본 뒤에 사라지면 로봇이 끝낸 것이다 */
		volatile boolean seenOnRobot;

		Session(String robotId, String sessionId, long userId) {
			this.robotId = robotId;
			this.sessionId = sessionId;
			this.userId = userId;
		}

		boolean isOpen() {
			return started.isDone() && !started.isCompletedExceptionally();
		}

		synchronized String boundConnection() {
			return connectionId;
		}

	}

}
