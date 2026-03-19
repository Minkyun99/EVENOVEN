package com.evenoven.api.route.dto.response;

import io.swagger.v3.oas.annotations.media.Schema;

import java.time.LocalDateTime;
import java.util.List;
import java.util.UUID;

@Schema(description = "루트 상세 응답")
public record RouteResponse(

        @Schema(description = "루트 ID", example = "55")
        Long routeId,

        @Schema(description = "루트 제목", example = "성수동 빵집 투어")
        String title,

        @Schema(description = "공개 여부", example = "true")
        Boolean isPublic,

        @Schema(description = "루트에 포함된 빵집 ID(UUID) 목록", example = "[\"550e8400-e29b-41d4-a716-446655440000\"]")
        List<UUID> bakeryIds,

        @Schema(description = "작성자 유저 ID", example = "12")
        Long ownerUserId,

        @Schema(description = "생성 시간", example = "2026-03-06T10:00:00")
        LocalDateTime createdAt,

        @Schema(description = "수정 시간", example = "2026-03-06T10:20:00")
        LocalDateTime updatedAt

) {}