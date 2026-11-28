package com.a201.backend.web;

import java.util.List;
import java.util.function.Function;

import org.springframework.data.domain.Page;

/**
 * 목록 응답 (API 2.4). page 는 0부터다.
 *
 * @param total 조건에 맞는 전체 개수
 */
public record PageResponse<T>(List<T> items, int page, int size, long total) {

	/** 요청하지 않았을 때의 size. @RequestParam 의 defaultValue 로 쓰려고 문자열로 둔다 */
	public static final String DEFAULT_SIZE = "20";

	public static final int MAX_SIZE = 100;

	/** 조회 시작 위치(page × size)가 int 를 넘지 않는 가장 큰 page. 넘으면 조회할 때 500 이 난다 */
	public static final int MAX_PAGE = Integer.MAX_VALUE / MAX_SIZE;

	public static <E, T> PageResponse<T> from(Page<E> page, Function<E, T> mapper) {
		return new PageResponse<>(page.getContent().stream().map(mapper).toList(), page.getNumber(), page.getSize(),
				page.getTotalElements());
	}

}
