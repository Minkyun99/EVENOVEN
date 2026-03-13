package com.evenoven.api.global.response;

import io.swagger.v3.oas.annotations.media.Schema;

import java.util.List;

@Schema(description = "페이지네이션 응답 데이터")
public record PageResponse<T>(

        @Schema(
                description = "현재 페이지의 데이터 목록"
        )
        List<T> content,

        @Schema(
                description = "현재 페이지 번호(0부터 시작)",
                example = "0"
        )
        int page,

        @Schema(
                description = "페이지당 조회 개수",
                example = "5"
        )
        int size,

        @Schema(
                description = "전체 데이터 개수",
                example = "23"
        )
        long totalElements,

        @Schema(
                description = "전체 페이지 수",
                example = "5"
        )
        int totalPages,

        @Schema(
                description = "다음 페이지 존재 여부",
                example = "true"
        )
        boolean hasNext
) {
    public static <T> PageResponse<T> of(
            List<T> content,
            int page,
            int size,
            long totalElements
    ) {
        int totalPages = (int) Math.ceil((double) totalElements / size);
        boolean hasNext = page + 1 < totalPages;

        return new PageResponse<>(
                content,
                page,
                size,
                totalElements,
                totalPages,
                hasNext
        );
    }
}