package com.evenoven.api.chat.dto.response;

import com.evenoven.api.chat.entity.ChatSession;
import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Builder;

import java.util.UUID;

@Schema(description = "게스트 채팅 세션 귀속 응답")
@Builder
public record ChatSessionClaimResponse(

        @Schema(
                description = "귀속 후 사용할 채팅 세션 ID(UUID). 기존 회원 세션이 있으면 해당 세션 ID, 없으면 귀속된 게스트 세션 ID.",
                example = "3fa85f64-5717-4562-b3fc-2c963f66afa6"
        )
        UUID sessionId,

        @Schema(
                description = "게스트 메시지가 기존 세션에 병합됐는지 여부. true면 기존 세션에 병합, false면 게스트 세션을 그대로 귀속.",
                example = "false"
        )
        boolean merged

) {
    public static ChatSessionClaimResponse of(ChatSession session, boolean merged) {
        return ChatSessionClaimResponse.builder()
                .sessionId(session.getId())
                .merged(merged)
                .build();
    }
}
