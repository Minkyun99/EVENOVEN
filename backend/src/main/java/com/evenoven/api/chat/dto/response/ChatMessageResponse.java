package com.evenoven.api.chat.dto.response;

import com.evenoven.api.chat.entity.ChatMessage;
import com.evenoven.api.chat.entity.ChatMessageRole;
import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Builder;

import java.time.LocalDateTime;

@Schema(description = "채팅 메시지")
@Builder
public record ChatMessageResponse(

        @Schema(description = "메시지 역할 (USER/ASSISTANT)", example = "USER")
        ChatMessageRole role,

        @Schema(description = "메시지 내용", example = "성수동에서 소금빵 맛있는 곳 추천해줘")
        String content,

        @Schema(description = "생성 시간", example = "2026-03-22T14:30:00")
        LocalDateTime createdAt

) {
    public static ChatMessageResponse from(ChatMessage message) {
        return ChatMessageResponse.builder()
                .role(message.getRole())
                .content(message.getContent())
                .createdAt(message.getCreatedAt())
                .build();
    }
}
