package com.evenoven.api.route.dto.response;

import io.swagger.v3.oas.annotations.media.ArraySchema;
import io.swagger.v3.oas.annotations.media.Schema;

import java.util.List;

@Schema(description = "루트 목록 페이지 응답")
public record RouteSummaryPageResponse(

        @ArraySchema(schema = @Schema(implementation = RouteSummaryResponse.class))
        @Schema(description = "현재 페이지의 루트 목록")
        List<RouteSummaryResponse> content,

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