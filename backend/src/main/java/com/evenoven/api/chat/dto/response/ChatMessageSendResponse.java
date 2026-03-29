package com.evenoven.api.chat.dto.response;

import com.fasterxml.jackson.annotation.JsonInclude;
import io.swagger.v3.oas.annotations.media.ArraySchema;
import io.swagger.v3.oas.annotations.media.Schema;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.UUID;

@Schema(description = "채팅 메시지 전송 응답")
@JsonInclude(JsonInclude.Include.NON_NULL)
public record ChatMessageSendResponse(

        @Schema(description = "채팅 세션 ID(UUID)", example = "3fa85f64-5717-4562-b3fc-2c963f66afa6")
        UUID sessionId,

        @Schema(description = "사용자가 보낸 메시지", example = "성수동에서 소금빵 맛있는 곳 추천해줘")
        String userMessage,

        @Schema(description = "AI 응답 메시지", example = "성수동에서는 몽심 베이커리와 성수제과를 추천드려요.")
        String assistantMessage,

        // ── 추천 빵집 flat 배열 ──────────────────────────────────────────────
        // FastAPI BakeryItem 구조 그대로 전달 (tripDayIndex, visitDate, schedule 포함)
        @ArraySchema(schema = @Schema(implementation = Map.class))
        @Schema(description = "추천된 빵집 목록 (flat)")
        List<Map<String, Object>> recommendedBakeries,

        // ── 일자별 그룹 배열 ─────────────────────────────────────────────────
        // [{ "day": 1, "date": "2026-03-28", "label": "1일차 (3/28)",
        //    "bakeries": [...], "summary": {...} }, ...]
        @ArraySchema(schema = @Schema(implementation = Map.class))
        @Schema(description = "일자별 빵집 일정 그룹 (당일/1박2일/2박3일)")
        List<Map<String, Object>> dailySchedules,

        // ── 총 여행 일수 ─────────────────────────────────────────────────────
        @Schema(description = "총 여행 일수 (1=당일, 2=1박2일, 3=2박3일)", example = "2")
        Integer tripDays,

        @Schema(description = "응답 생성 시간", example = "2026-03-23T14:30:00")
        LocalDateTime createdAt
) {
}