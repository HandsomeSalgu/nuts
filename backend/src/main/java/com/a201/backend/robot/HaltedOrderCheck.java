package com.a201.backend.robot;

import java.util.Objects;

import org.springframework.stereotype.Component;

import com.a201.backend.robot.RobotStateStore.RobotSnapshot;
import com.a201.backend.task.RobotView;
import com.a201.backend.task.TaskService;

/**
 * 멈춘 작업인데 로봇이 그 작업의 지시를 실행하고 있으면 pause 를 보낸다 (통신 규격 6.4, task-state.md 9장 6번,
 * 2026-11-03 사용자 결정). 응답 없음으로 정리한 지시나 resume 이 늦게 실행됐거나, 끊겨서 pause 가 닿지 않았던 로봇이
 * 다시 붙은 경우다. 작업 상태는 바꾸지 않는다. 결과는 운영자 중단처럼 {@link InstantActionCheck} 가 확인한다.
 *
 * <p>state 는 1Hz 로 같은 값이 계속 오므로 아래 때만 본다. 로봇이 pause 를 거부해도 같은 state 에는 다시 보내지 않는다.
 * <ul>
 * <li>state 의 지시(orderId)나 지시 상태(orderState)가 바뀔 때</li>
 * <li>로봇이 ONLINE 이 된 뒤 받은 첫 state (서버가 시작해 처음 받을 때도)</li>
 * <li>서버가 브로커에 다시 붙어 받은 retain state</li>
 * <li>운영자가 보낸 pause 가 응답 없음(NO_ACK)으로 끝났을 때 (한 번 더). 서버가 보낸 pause 의 응답 없음에는 다시 보내지 않는다</li>
 * </ul>
 * 로봇이 연결되어 있지 않으면 보내지 않는다. retain 으로 남은 끊긴 로봇의 state 는 지금 모습이 아니다.
 *
 * <p>로봇 정지 명령이라 사람 리뷰 2인 대상이다. 통신 단절(R-2)·정지 버튼(R-1)에 따른 처리는 넣지 않았다.
 */
@Component
class HaltedOrderCheck {

	private final TaskService taskService;

	private final RobotStateStore store;

	private final RobotPublisher publisher;

	HaltedOrderCheck(TaskService taskService, RobotStateStore store, RobotPublisher publisher) {
		this.taskService = taskService;
		this.store = store;
		this.publisher = publisher;
	}

	/**
	 * state 를 받았을 때. 지시 수락과 즉시 명령 결과를 반영한 뒤에 불러야 한다. resume 이 받아들여져 RUNNING 이 된 작업에
	 * pause 를 보내지 않기 위해서다.
	 *
	 * @param previous 바로 전에 받은 state. 처음이면 null
	 * @param fresh    바뀌지 않았어도 볼 state 인지: ONLINE 이 된 뒤 첫 state 이거나 retain state
	 */
	void onState(String robotId, RobotState previous, RobotState current, boolean fresh) {
		if (current.orderId() == null || !RobotView.isMoving(current.orderState())) {
			return;
		}
		if (!fresh && previous != null && current.orderId().equals(previous.orderId())
				&& Objects.equals(current.orderState(), previous.orderState())) {
			return;
		}
		if (store.get(robotId).map(RobotSnapshot::connected).orElse(false)) {
			pause(current.orderId());
		}
	}

	/**
	 * 운영자가 보낸 pause 가 응답 없음으로 끝났다 (2026-11-03 결정). 로봇이 연결되어 있고 다시 연결된 뒤의 state 에 아직
	 * 지시를 실행하는 것으로 보이면 한 번 더 보낸다. 끊긴 동안 pause 가 만료됐거나 결과를 기다리는 동안 재연결 기회가 지나간 경우다.
	 */
	void onOperatorPauseUnanswered(String robotId) {
		store.get(robotId)
			.filter(snapshot -> snapshot.connected() && !snapshot.stateStale() && snapshot.state() != null)
			.map(RobotSnapshot::state)
			.filter(state -> state.orderId() != null && RobotView.isMoving(state.orderState()))
			.ifPresent(state -> pause(state.orderId()));
	}

	private void pause(String orderId) {
		// 트랜잭션이 커밋된 뒤에 보낸다. 커밋 전에 보내면 DB 에 없는 조작의 결과가 먼저 올 수 있다
		taskService.pauseHaltedOrder(orderId)
			.ifPresent(pause -> publisher.publishInstantAction(pause.robotId(), pause.actionId(),
					pause.instantAction()));
	}

}
