package com.a201.backend.metrics;

import java.time.Clock;
import java.util.List;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.a201.backend.auth.AppUser;
import com.a201.backend.task.InvalidTaskTransitionException;
import com.a201.backend.task.Task;
import com.a201.backend.task.TaskNotFoundException;
import com.a201.backend.task.TaskRepository;

/**
 * 서버 밖 개입의 사후 기록 (API 4.9, -154). 작업이 끝난 뒤에만 남기고, 작업 상태는 바꾸지 않는다.
 * 판정은 저장하지 않으므로 나중에 남기거나 지운 기록도 다음 내려받기부터 반영된다.
 */
@Service
public class InterventionService {

	private final TaskRepository tasks;

	private final InterventionRepository interventions;

	private final Clock clock;

	InterventionService(TaskRepository tasks, InterventionRepository interventions, Clock clock) {
		this.tasks = tasks;
		this.interventions = interventions;
		this.clock = clock;
	}

	/**
	 * @param stepSeq 단계 안(STEP)이면 그 작업의 단계 번호, 아니면 null
	 * @param note    메모. 생략할 수 있다
	 * @param userId  기록을 남긴 운영자 (로그인한 계정)
	 */
	@Transactional
	public Intervention record(long taskId, InterventionPhase phase, Integer stepSeq, InterventionType type,
			String note, long userId) {
		Task task = tasks.findWithStepsById(taskId).orElseThrow(() -> new TaskNotFoundException(taskId));
		if (!task.getStatus().isTerminal()) {
			throw new InvalidTaskTransitionException(taskId, task.getStatus(), "서버 밖 개입을 기록");
		}
		if ((phase == InterventionPhase.STEP) != (stepSeq != null)) {
			throw new InvalidInterventionException("step_seq 는 phase 가 STEP 일 때만 넣는다");
		}
		if (stepSeq != null && task.getSteps().stream().noneMatch(step -> step.getSeq() == stepSeq)) {
			throw new InvalidInterventionException("작업 " + taskId + " 에 단계 " + stepSeq + " 이 없다");
		}
		AppUser recordedBy = tasks.findOperator(userId)
			.orElseThrow(() -> new IllegalStateException("계정 " + userId + " 이 없다"));
		return interventions.save(new Intervention(taskId, phase, stepSeq, type, note, recordedBy, clock.instant()));
	}

	@Transactional(readOnly = true)
	public List<Intervention> list(long taskId) {
		requireTask(taskId);
		return interventions.findByTaskIdOrderById(taskId);
	}

	@Transactional
	public void delete(long taskId, long interventionId) {
		requireTask(taskId);
		interventions.delete(interventions.findByIdAndTaskId(interventionId, taskId)
			.orElseThrow(() -> new InterventionNotFoundException(taskId, interventionId)));
	}

	private void requireTask(long taskId) {
		if (!tasks.existsById(taskId)) {
			throw new TaskNotFoundException(taskId);
		}
	}

}
