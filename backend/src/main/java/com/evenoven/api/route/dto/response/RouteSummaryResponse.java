package com.evenoven.api.route.dto.response;

import io.swagger.v3.oas.annotations.media.Schema;

import java.time.LocalDateTime;

@Schema(description = "루트 요약 정보(목록용)")
public record RouteSummaryResponse(

        @Schema(
                description = "루트 ID",
                example = "55"
        )
        Long routeId,

        @Schema(
                description = "루트 제목",
                example = "성수동 빵집 투어"
        )
        String title,

        @Schema(
                description = "공개 여부",
                example = "true"
        )
        Boolean isPublic,

        @Schema(
                description = "루트에 포함된 빵집 수",
                example = "3"
        )
        Integer bakeryCount,

        @Schema(
                description = "작성자 유저 ID",
                example = "12"
        )
        Long ownerUserId,

        @Schema(
                description = "작성자 닉네임",
                example = "빵순이"
        )
        String ownerNickname,

        @Schema(
                description = "생성 시간",
                example = "2026-03-23T10:00:00"
        )
        LocalDateTime createdAt
) {
}