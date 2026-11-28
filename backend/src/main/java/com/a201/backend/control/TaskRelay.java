package com.a201.backend.control;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.event.TransactionalEventListener;
import org.springframework.transaction.support.TransactionTemplate;

import com.a201.backend.task.OperatorActionChanged;
import com.a201.backend.task.TaskChanged;
import com.a201.backend.task.TaskService;
import com.a201.backend.task.api.TaskSummaryResponse;

/**
 * 작업이 바뀌면 커밋된 뒤에 task.updated 를 보낸다 (API 10.2). 내용은 작업 목록 항목(API 4.3)과 같다.
 * 운영자 조작의 결과가 정해지면 operator_action.updated 를 보낸다.
 * 롤백되면 보내지 않는다. 같은 트랜잭션에서 여러 번 바뀌면 여러 번 보낸다(화면은 마지막 값만 쓴다).
 * 커밋 뒤에 부르는 쪽(로봇 이벤트 처리, API)으로 예외를 내지 않는다. 내면 다음 지시를 보내지 못하거나 커밋된 요청이 500 이 된다.
 */
@Component
class TaskRelay {

	private static final Logger log = LoggerFactory.getLogger(TaskRelay.class);

	private final ControlBroadcaster broadcaster;

	private final TaskService taskService;

	/** 커밋이 끝난 트랜잭션에 끼지 않도록 새 읽기 트랜잭션으로 읽는다 */
	private final TransactionTemplate readOnlyNew;

	TaskRelay(ControlBroadcaster broadcaster, TaskService taskService, PlatformTransactionManager transactionManager) {
		this.broadcaster = broadcaster;
		this.taskService = taskService;
		this.readOnlyNew = new TransactionTemplate(transactionManager);
		this.readOnlyNew.setPropagationBehavior(TransactionDefinition.PROPAGATION_REQUIRES_NEW);
		this.readOnlyNew.setReadOnly(true);
	}

	@TransactionalEventListener
	void onTaskChanged(TaskChanged changed) {
		if (!broadcaster.hasListeners()) {
			return;
		}
		try {
			TaskSummaryResponse summary = readOnlyNew
				.execute(status -> TaskSummaryResponse.from(taskService.getSummary(changed.taskId())));
			broadcaster.send("task.updated", summary);
		}
		catch (RuntimeException e) {
			log.error("관제 화면에 작업 {} 를 보내지 못했다", changed.taskId(), e);
		}
	}

	/** 내용은 이벤트 그대로다: operator_action_id, task_id, action, result, reject_reason (API 10.2) */
	@TransactionalEventListener
	void onOperatorActionChanged(OperatorActionChanged changed) {
		broadcaster.send("operator_action.updated", changed);
	}

}
