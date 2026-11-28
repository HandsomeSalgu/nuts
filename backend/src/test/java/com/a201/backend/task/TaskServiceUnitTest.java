package com.a201.backend.task;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.io.IOException;
import java.sql.SQLException;
import java.time.Clock;
import java.util.List;

import org.hibernate.exception.ConstraintViolationException;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.boot.env.YamlPropertySourceLoader;
import org.springframework.core.env.MutablePropertySources;
import org.springframework.core.env.PropertySourcesPropertyResolver;
import org.springframework.core.io.ClassPathResource;
import org.springframework.dao.DataIntegrityViolationException;

/** DB 제약 위반을 이름으로 구분하는지 확인한다. 실제 DB 로 막히는 경우는 TaskServiceTests 에서 본다. */
class TaskServiceUnitTest {

	@Test
	void constraintNameIsReadFromHibernateCause() {
		assertThat(TaskService.violatedConstraint(violation("TASK_ANOMALY_EVENT_UK")))
				.isEqualTo(TaskService.ANOMALY_EVENT_UK);
		assertThat(TaskService.violatedConstraint(new DataIntegrityViolationException("no cause"))).isNull();
	}

	@Test
	void unrelatedIntegrityErrorIsNotReportedAsConflict() {
		TaskRepository tasks = mock(TaskRepository.class);
		DataIntegrityViolationException error = violation("task_step_step_check");
		when(tasks.saveAndFlush(any(Task.class))).thenThrow(error);
		TaskService service = new TaskService(tasks, equipmentId -> true, equipmentId -> List.of(), Clock.systemUTC(), event -> {
		}, "mm-01", false);

		assertThatThrownBy(() -> service.create("eq-01", null)).isSameAs(error);
	}

	/** 승인 설정(a201.approval.required)은 작업을 만들 때 작업에 옮겨 둔다 */
	@Test
	void approvalSettingIsCopiedToNewTasks() {
		assertThat(taskCreatedWith(true).isApprovalRequired()).isTrue();
		assertThat(taskCreatedWith(false).isApprovalRequired()).isFalse();
	}

	/** 운영 설정은 승인을 켜 두고, 테스트 설정(config/application.yml)은 끈다 */
	@Test
	void approvalIsOnByDefaultInProductionSettings() throws IOException {
		var sources = new YamlPropertySourceLoader().load("main", new ClassPathResource("application.yml"));
		var resolver = new PropertySourcesPropertyResolver(new MutablePropertySources());
		Object raw = sources.getFirst().getProperty("a201.approval.required");

		assertThat(raw).as("환경 변수 OPERATOR_APPROVAL_REQUIRED 로 끌 수 있다")
			.hasToString("${OPERATOR_APPROVAL_REQUIRED:true}");
		assertThat(resolver.resolveRequiredPlaceholders(raw.toString())).isEqualTo("true");
	}

	/** 저장하려던 작업. 저장소는 가짜라 저장을 실패시키고 넘겨받은 작업만 본다 */
	private static Task taskCreatedWith(boolean approvalRequired) {
		TaskRepository tasks = mock(TaskRepository.class);
		DataIntegrityViolationException error = violation("task_step_step_check");
		when(tasks.saveAndFlush(any(Task.class))).thenThrow(error);
		TaskService service = new TaskService(tasks, equipmentId -> true, equipmentId -> List.of(), Clock.systemUTC(),
				event -> {
				}, "mm-01", approvalRequired);
		assertThatThrownBy(() -> service.create("eq-01", null)).isSameAs(error);
		ArgumentCaptor<Task> saved = ArgumentCaptor.forClass(Task.class);
		verify(tasks).saveAndFlush(saved.capture());
		return saved.getValue();
	}

	private static DataIntegrityViolationException violation(String constraint) {
		return new DataIntegrityViolationException("violation",
				new ConstraintViolationException("violation", new SQLException("violation"), constraint));
	}

}
