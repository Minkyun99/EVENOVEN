package com.evenoven.api.chat.dto.response;

import com.evenoven.api.chat.entity.ChatSession;
import com.evenoven.api.chat.entity.ChatSessionStatus;
import io.swagger.v3.oas.annotations.media.ArraySchema;
import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Builder;

import java.time.LocalDateTime;
import java.util.List;
import java.util.UUID;

@Schema(description = "채팅 세션 응답")
@Builder
public record ChatSessionResponse(

        @Schema(description = "채팅 세션 ID(UUID)", example = "3fa85f64-5717-4562-b3fc-2c963f66afa6")
        UUID sessionId,

        @Schema(description = "세션 상태 (ACTIVE/ENDED)", example = "ACTIVE")
        ChatSessionStatus status,

        @ArraySchema(schema = @Schema(implementation = ChatMessageResponse.class))
        @Schema(description = "대화 메시지 목록")
        List<ChatMessageResponse> messages,

        @Schema(description = "세션 생성 시간", example = "2026-03-23T14:20:00")
        LocalDateTime createdAt

) {
    public static ChatSessionResponse of(ChatSession session, List<ChatMessageResponse> messages) {
        return ChatSessionResponse.builder()
                .sessionId(session.getId())
                .status(session.getStatus())
                .messages(messages)
                .createdAt(session.getCreatedAt())
                .build();
    }
}
