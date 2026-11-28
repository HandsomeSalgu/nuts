package com.a201.backend.task.api;

import static com.a201.backend.task.api.TaskResponse.kst;
import static com.a201.backend.task.api.TaskResponse.username;

import java.time.OffsetDateTime;
import java.util.Comparator;
import java.util.List;
import java.util.stream.Stream;

import com.a201.backend.task.FailureCode;
import com.a201.backend.task.OperatorAction;
import com.a201.backend.task.OperatorActionResult;
import com.a201.backend.task.OperatorActionSource;
import com.a201.backend.task.OperatorActionType;
import com.a201.backend.task.Task;
import com.a201.backend.task.TaskApproval;
import com.a201.backend.task.TaskStatus;
import com.a201.backend.task.TaskStatusChange;

/** 작업 타임라인 (API 4.4). 항목은 시간순이고, kind 로 종류를 나눈다. */
public record TaskHistoryResponse(long taskId, List<Entry> entries) {

	public sealed interface Entry permits StatusEntry, OperatorEntry, ApprovalEntry {

		OffsetDateTime at();

	}

	/**
	 * 작업 상태가 바뀌었다.
	 *
	 * @param reason HALTED 로 바뀐 이유 (실패 코드). 다른 변화는 null
	 */
	public record StatusEntry(OffsetDateTime at, String kind, TaskStatus fromStatus, TaskStatus toStatus,
			FailureCode reason) implements Entry {

		static StatusEntry from(TaskStatusChange change) {
			return new StatusEntry(kst(change.getChangedAt()), "STATUS", change.getFromStatus(), change.getToStatus(),
					change.getReason());
		}

	}

	/**
	 * 운영자가 중단·재개·종료했다. at 은 요청한 시각이고, result 는 지금까지의 로봇 응답이다.
	 *
	 * @param source 운영자 요청인지, 멈춘 작업인데 로봇이 움직여 서버가 보낸 pause 인지 (API 4.5)
	 * @param user   조작한 운영자의 gitlab_username. 서버가 보낸 조작이거나 V12 전에 남긴 조작이면 null
	 */
	public record OperatorEntry(OffsetDateTime at, String kind, OperatorActionType action,
			OperatorActionSource source, OperatorActionResult result, String user) implements Entry {

		static OperatorEntry from(OperatorAction action) {
			return new OperatorEntry(kst(action.getRequestedAt()), "OPERATOR", action.getAction(), action.getSource(),
					action.getResult(), username(action.getRequestedBy()));
		}

	}

	/**
	 * 운영자가 정비를 승인하거나 거절했다 (API 4.13). 중단·재개·종료(OPERATOR)와 따로 남는다.
	 *
	 * @param approved 승인이면 true, 거절이면 false
	 * @param user     승인·거절한 운영자의 gitlab_username
	 */
	public record ApprovalEntry(OffsetDateTime at, String kind, boolean approved, String user) implements Entry {

		static ApprovalEntry from(TaskApproval approval) {
			return new ApprovalEntry(kst(approval.getDecidedAt()), "APPROVAL", approval.isApproved(),
					username(approval.getDecidedBy()));
		}

	}

	/**
	 * 같은 시각이면 운영자 조작을 상태 변경보다 먼저 둔다. 조작이 상태를 바꾼 것이기 때문이다 (중단 → HALTED, 재개 → RUNNING).
	 * 정렬은 안정적이라 같은 종류끼리는 기록한 순서를 지킨다.
	 */
	public static TaskHistoryResponse of(Task task) {
		Stream<Entry> operators = task.getOperatorActions().stream().map(OperatorEntry::from);
		Stream<Entry> approvals = Stream.ofNullable(task.getApproval()).map(ApprovalEntry::from);
		Stream<Entry> statuses = task.getStatusChanges().stream().map(StatusEntry::from);
		List<Entry> entries = Stream.of(operators, approvals, statuses)
			.flatMap(entry -> entry)
			.sorted(Comparator.comparing(Entry::at))
			.toList();
		return new TaskHistoryResponse(task.getId(), entries);
	}

}
