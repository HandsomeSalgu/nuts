package com.a201.backend.robot;

import org.springframework.stereotype.Component;

import com.a201.backend.robot.RobotStateStore.RobotSnapshot;
import com.a201.backend.task.OperatorRequest;
import com.a201.backend.task.RobotView;
import com.a201.backend.task.TaskService;

/**
 * 운영자의 중단·재개·종료 (FR-23, D10, API 4.5~4.7)와 정비 승인·거절 (API 4.13).
 * 작업에 조작을 남기고 커밋한 뒤 로봇에 보낸다.
 * 커밋 전에 보내면 DB 에 없는 조작의 결과가 먼저 올 수 있다. 결과는 {@link InstantActionCheck} 가 확인한다.
 *
 * userId 는 조작한 운영자(로그인한 계정)로 조작 기록에 남는다.
 *
 * <p>작업 상태 전이와 로봇 정지 명령이라 사람 리뷰 2인 대상이다. 통신 단절(R-2)·정지 버튼(R-1)에 따른 처리는 넣지 않았다.
 */
@Component
public class OperatorCommands {

	private final TaskService taskService;

	private final RobotStateStore store;

	private final RobotPublisher publisher;

	OperatorCommands(TaskService taskService, RobotStateStore store, RobotPublisher publisher) {
		this.taskService = taskService;
		this.store = store;
		this.publisher = publisher;
	}

	/**
	 * 중단 (API 4.5). 작업은 바로 HALTED 이고 로봇에 pause 를 보낸다.
	 * 로봇이 끊겨 있어도 서버 쪽 멈춤은 남긴다. pause 가 만료(3초) 안에 닿지 않으면 결과가 NO_ACK 다.
	 */
	public OperatorRequest stop(long taskId, long userId) {
		return send(taskService.stop(taskId, userId));
	}

	/**
	 * 재개 (API 4.6). 로봇이 연결되어 있지 않거나 state 를 받은 적이 없으면 받지 않는다 (409 ROBOT_OFFLINE).
	 * 로봇이 일시정지 중이면 resume 을 보내고 작업은 HALTED 로 둔다. 지시가 끝났거나 로봇에 없으면 새 지시를 보내고
	 * 작업은 바로 RUNNING 이다. 무엇을 보낼지는 서버 메모리의 최신 state 로 정한다 (통신 규격 6.4).
	 */
	public OperatorRequest resume(long taskId, long userId) {
		return send(taskService.resume(taskId, userId, this::view));
	}

	/**
	 * 종료 (API 4.7). 작업은 바로 끝나고(ABORTED, 복귀만 남았으면 판정대로), 지시가 살아 있으면 cancel 을 보낸다. 로봇 state 에서 그 지시가 이미
	 * 끝났거나 없으면 보내지 않는다. 복귀 지시는 보내지 않는다
	 */
	public OperatorRequest abort(long taskId, long userId) {
		return send(taskService.abort(taskId, userId, this::view));
	}

	/**
	 * 정비 승인·거절 (API 4.13). 승인이면 첫 정비 지시를, 거절이면 복귀 지시를 커밋한 뒤 보낸다.
	 * 로봇이 끊겨 있어도 받는다. 지시가 닿지 않으면 다른 지시처럼 응답 없음으로 멈추고, 재개하면 다시 보낸다.
	 */
	public void decideApproval(long taskId, boolean approved, String note, long userId) {
		TaskService.ApprovalDecision decision = taskService.decideApproval(taskId, approved, note, userId);
		publisher.publishOrder(decision.robotId(), decision.order());
	}

	/**
	 * 서버 메모리의 최신 연결 상태와 state. 받은 적 없으면 모르는 로봇이다.
	 * 로봇이 다시 연결된 뒤 새 state 가 아직 없으면 state 를 모르는 것으로 본다. 재시작한 로봇은 그 전 지시를 잃었을 수 있다.
	 */
	private RobotView view(String robotId) {
		return store.get(robotId).map(OperatorCommands::view).orElse(RobotView.UNKNOWN);
	}

	private static RobotView view(RobotSnapshot snapshot) {
		RobotState state = snapshot.state();
		return state == null || snapshot.stateStale() ? new RobotView(snapshot.connected(), false, null, null)
				: new RobotView(snapshot.connected(), true, state.orderId(), state.orderState());
	}

	private OperatorRequest send(OperatorRequest request) {
		if (request.instantAction() != null) {
			publisher.publishInstantAction(request.robotId(), request.actionId(), request.instantAction());
		}
		if (request.order() != null) {
			publisher.publishOrder(request.robotId(), request.order());
		}
		return request;
	}

}
