package com.evenoven.api.chat.dto.request;

import io.swagger.v3.oas.annotations.media.Schema;

import java.util.UUID;

@Schema(description = "채팅 세션 생성 요청")
public record ChatSessionCreateRequest(
        @Schema(
                description = "게스트 세션 키(UUID). 비회원일 때만 필요합니다.",
                example = "3fa85f64-5717-4562-b3fc-2c963f66afa6",
                nullable = true
        )
        UUID guestSessionKey
) {
}
