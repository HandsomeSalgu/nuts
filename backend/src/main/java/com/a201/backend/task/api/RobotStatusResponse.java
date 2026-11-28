package com.a201.backend.task.api;

import static com.a201.backend.task.api.TaskResponse.kst;

import java.time.OffsetDateTime;
import java.util.List;

import com.a201.backend.robot.RobotState;
import com.a201.backend.robot.RobotState.Battery;
import com.a201.backend.robot.RobotState.Pose;
import com.a201.backend.robot.RobotState.RobotError;
import com.a201.backend.robot.RobotStateStore.RobotSnapshot;
import com.a201.backend.task.TaskService;

/**
 * 로봇 현재 상태 (API 8.1). 서버 메모리의 최신 로봇 state(통신 규격 4.2)에 연결 상태(4.1)를 더한다.
 * 연결된 적이 없으면 connected 가 false 이고 나머지는 비어 있다.
 *
 * @param lastSeenAt 로봇 메시지를 마지막으로 받은 서버 시각
 * @param taskId     orderId 로 찾은 작업. 서버가 보낸 지시가 아니면 비어 있다
 * @param step       실행 중인 단계 (state 의 stepAction)
 */
public record RobotStatusResponse(
		String robotId,
		boolean connected,
		OffsetDateTime lastSeenAt,
		String mode,
		Long taskId,
		String orderId,
		String orderState,
		Integer stepSeq,
		String step,
		Pose pose,
		String bitId,
		List<Battery> battery,
		List<RobotError> errors) {

	static RobotStatusResponse unknown(String robotId) {
		return new RobotStatusResponse(robotId, false, null, null, null, null, null, null, null, null, null, null,
				null);
	}

	/** API 8.1 과 관제 실시간 전송의 robot.status가 같은 값을 쓴다. 작업은 state 의 지시로 찾는다 */
	public static RobotStatusResponse of(RobotSnapshot snapshot, TaskService taskService) {
		String orderId = snapshot.state() == null ? null : snapshot.state().orderId();
		Long taskId = orderId == null ? null : taskService.findTaskIdByOrderId(orderId).orElse(null);
		return from(snapshot, taskId);
	}

	private static RobotStatusResponse from(RobotSnapshot snapshot, Long taskId) {
		RobotState state = snapshot.state();
		if (state == null) {
			return new RobotStatusResponse(snapshot.robotId(), snapshot.connected(), kst(snapshot.lastSeenAt()), null,
					null, null, null, null, null, null, null, null, null);
		}
		return new RobotStatusResponse(snapshot.robotId(), snapshot.connected(), kst(snapshot.lastSeenAt()),
				state.mode(), taskId, state.orderId(), state.orderState(), state.stepSeq(), state.stepAction(),
				state.pose(), state.bitId(), state.battery(), state.errors());
	}

}
