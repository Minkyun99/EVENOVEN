package com.evenoven.api.review.dto.response;

import io.swagger.v3.oas.annotations.media.ArraySchema;
import io.swagger.v3.oas.annotations.media.Schema;

import java.util.List;

@Schema(description = "리뷰 목록 페이지 응답")
public record ReviewPageResponse(

        @ArraySchema(schema = @Schema(implementation = ReviewResponse.class))
        @Schema(description = "현재 페이지의 리뷰 목록")
        List<ReviewResponse> content,

        @Schema(description = "현재 페이지 번호(0부터 시작)", example = "0")
        int page,

        @Schema(description = "페이지당 조회 개수", example = "5")
        int size,

        @Schema(description = "전체 데이터 개수", example = "23")
        long totalElements,

        @Schema(description = "전체 페이지 수", example = "5")
        int totalPages,

        @Schema(description = "다음 페이지 존재 여부", example = "true")
        boolean hasNext
) {
}