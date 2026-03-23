package com.evenoven.api.route.dto.request;

import io.swagger.v3.oas.annotations.media.Schema;

import java.util.List;
import java.util.UUID;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.Size;

@Schema(description = "루트 생성/수정 요청")
public record RouteRequest(

        @NotBlank(message = "title은 필수입니다.")
        @Size(min = 1, max = 50, message = "title은 최소 1자 최대 50자입니다.")
        @Schema(description = "루트 제목", example = "성수동 빵집 투어", minLength = 1, maxLength = 50)
        String title,

        @Schema(description = "공개 여부", example = "true")
        boolean isPublic,

        @NotEmpty(message = "bakeryIds는 최소 1개 이상이어야 합니다.")
        @Size(min = 1, max = 15, message = "bakeryIds는 최대 15개까지 가능합니다.")
        @Schema(description = "루트에 포함할 빵집 ID(UUID) 목록",
                example = "[\"11111111-1111-1111-1111-111111111111\", \"22222222-2222-2222-2222-222222222222\", \"33333333-3333-3333-3333-333333333333\"]")
        List<UUID> bakeryIds
) {
}