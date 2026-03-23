package com.evenoven.api.chat.dto.response;

import com.evenoven.api.bakery.dto.response.BakerySummaryResponse;
import io.swagger.v3.oas.annotations.media.ArraySchema;
import io.swagger.v3.oas.annotations.media.Schema;

import java.time.LocalDateTime;
import java.util.List;
import java.util.UUID;

@Schema(description = "채팅 메시지 전송 응답")
public record ChatMessageSendResponse(

        @Schema(
                description = "채팅 세션 ID(UUID)",
                example = "3fa85f64-5717-4562-b3fc-2c963f66afa6"
        )
        UUID sessionId,

        @Schema(
                description = "사용자가 보낸 메시지",
                example = "성수동에서 소금빵 맛있는 곳 추천해줘"
        )
        String userMessage,

        @Schema(
                description = "AI 응답 메시지",
                example = "성수동에서는 몽심 베이커리와 성수제과를 추천드려요."
        )
        String assistantMessage,

        @ArraySchema(schema = @Schema(implementation = BakerySummaryResponse.class))
        @Schema(description = "추천된 빵집 목록")
        List<BakerySummaryResponse> recommendedBakeries,

        @Schema(
                description = "응답 생성 시간",
                example = "2026-03-23T14:30:00"
        )
        LocalDateTime createdAt
) {
}