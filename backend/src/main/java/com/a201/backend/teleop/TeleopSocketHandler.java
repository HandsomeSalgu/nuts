package com.a201.backend.teleop;

import java.io.IOException;
import java.security.Principal;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Component;
import org.springframework.web.socket.CloseStatus;
import org.springframework.web.socket.TextMessage;
import org.springframework.web.socket.WebSocketSession;
import org.springframework.web.socket.handler.TextWebSocketHandler;
import org.springframework.web.util.UriComponentsBuilder;

import com.a201.backend.auth.OperatorPrincipal;
import com.a201.backend.robot.TeleopCommand;
import com.a201.backend.robot.TeleopSessions;
import com.a201.backend.task.RobotNotFoundException;
import com.a201.backend.task.TaskService;

import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * 원격 조작 연결 /ws/teleop?robot_id= (API 10.4). 화면 → 서버로 teleop.command 를 받아
 * {@link TeleopSessions#command} 에 넘기고, 서버 → 화면은 {@link TeleopBroadcaster} 가 보낸다.
 * 연결이 닫히면 이 연결에 묶인 세션을 바로 끝낸다 (원격 조작 규격 7장).
 */
@Component
class TeleopSocketHandler extends TextWebSocketHandler {

	static final String ROBOT_ID_PARAM = "robot_id";

	static final String COMMAND = "teleop.command";

	private static final String ROBOT = "teleop.robotId";

	private static final String USER = "teleop.userId";

	private static final Logger log = LoggerFactory.getLogger(TeleopSocketHandler.class);

	private final TeleopBroadcaster broadcaster;

	private final TeleopSessions sessions;

	private final TaskService taskService;

	private final JsonMapper json;

	TeleopSocketHandler(TeleopBroadcaster broadcaster, TeleopSessions sessions, TaskService taskService,
			JsonMapper json) {
		this.broadcaster = broadcaster;
		this.sessions = sessions;
		this.taskService = taskService;
		this.json = json;
	}

	/** robot_id 가 없거나 모르는 로봇이면 닫는다 (1008) */
	@Override
	public void afterConnectionEstablished(WebSocketSession session) throws IOException {
		String robotId = session.getUri() == null ? null
				: UriComponentsBuilder.fromUri(session.getUri()).build().getQueryParams().getFirst(ROBOT_ID_PARAM);
		Long userId = userId(session.getPrincipal());
		if (robotId == null || userId == null || !knownRobot(robotId)) {
			session.close(CloseStatus.POLICY_VIOLATION.withReason("robot_id 가 없거나 모르는 로봇이다"));
			return;
		}
		session.getAttributes().put(ROBOT, robotId);
		session.getAttributes().put(USER, userId);
		broadcaster.open(session, robotId);
	}

	/** teleop.command 만 받는다. 형식이 틀리거나 받을 수 없는 명령은 버린다 (화면에 따로 알리지 않는다) */
	@Override
	protected void handleTextMessage(WebSocketSession session, TextMessage message) {
		if (!(session.getAttributes().get(ROBOT) instanceof String robotId)
				|| !(session.getAttributes().get(USER) instanceof Long userId)) {
			return;
		}
		TeleopCommand command;
		try {
			JsonNode envelope = json.readTree(message.getPayload());
			JsonNode type = envelope.get("type");
			JsonNode payload = envelope.get("payload");
			if (type == null || !type.isString() || !COMMAND.equals(type.asString()) || payload == null
					|| !payload.isObject()) {
				return;
			}
			command = json.treeToValue(payload, TeleopCommand.class);
		}
		catch (JacksonException e) {
			log.debug("원격 조작 화면 {} 의 메시지를 읽지 못했다: {}", session.getId(), e.getOriginalMessage());
			return;
		}
		if (!sessions.command(robotId, userId, session.getId(), command)) {
			log.debug("원격 조작 화면 {} 의 명령을 버렸다 (세션·값·간격)", session.getId());
		}
	}

	@Override
	public void afterConnectionClosed(WebSocketSession session, CloseStatus status) {
		broadcaster.close(session);
		sessions.connectionClosed(session.getId());
	}

	private boolean knownRobot(String robotId) {
		try {
			taskService.requireRobot(robotId);
			return true;
		}
		catch (RobotNotFoundException e) {
			return false;
		}
	}

	/** 세션 쿠키로 로그인한 운영자 (API 9.1) */
	private static Long userId(Principal principal) {
		return principal instanceof Authentication authentication
				&& authentication.getPrincipal() instanceof OperatorPrincipal operator ? operator.userId() : null;
	}

}
