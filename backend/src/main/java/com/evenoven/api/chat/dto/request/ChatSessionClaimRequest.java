package com.evenoven.api.chat.dto.request;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.NotNull;

import java.util.UUID;

@Schema(description = "게스트 채팅 세션 귀속 요청")
public record ChatSessionClaimRequest(

        @NotNull
        @Schema(
                description = "귀속할 게스트 세션 키(UUID). 로컬스토리지에 저장된 값.",
                example = "3fa85f64-5717-4562-b3fc-2c963f66afa6"
        )
        UUID guestSessionKey

) {}
