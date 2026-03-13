package com.evenoven.api.chat.dto.request;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

@Schema(description = "채팅 메시지 전송 요청")
public record ChatMessageRequest(
        @NotBlank
        @Size(min = 1, max = 1000)
        @Schema(
                description = "사용자 메시지",
                example = "성수동에서 소금빵 맛있는 곳 추천해줘",
                minLength = 1,
                maxLength = 1000
        )
        String message

) {}