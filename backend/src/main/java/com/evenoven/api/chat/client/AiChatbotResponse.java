package com.evenoven.api.chat.client;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;

import java.util.List;
import java.util.Map;

@JsonIgnoreProperties(ignoreUnknown = true)
public record AiChatbotResponse(

        boolean success,

        @JsonProperty("session_id")
        String sessionId,

        @JsonProperty("user_id")
        String userId,

        String answer,

        @JsonProperty("normalized_keyword")
        Map<String, Object> normalizedKeyword,

        @JsonProperty("final_query")
        String finalQuery,

        @JsonProperty("answer_summary")
        String answerSummary,

        @JsonProperty("short_memory")
        String shortMemory,

        @JsonProperty("search_queries")
        List<String> searchQueries,

        // ── 추천 빵집 flat 배열 ──────────────────────────────────────────────
        // 각 항목은 FastAPI BakeryItem 구조 그대로 (Map으로 수신)
        @JsonProperty("recommendedBakeries")
        List<Map<String, Object>> recommendedBakeries,

        // ── 일자별 그룹 배열 ─────────────────────────────────────────────────
        // [{ "day": 1, "date": "2026-03-28", "label": "1일차 (3/28)",
        //    "bakeries": [...], "summary": {...} }, ...]
        @JsonProperty("dailySchedules")
        List<Map<String, Object>> dailySchedules,

        // ── 총 여행 일수 (1=당일, 2=1박2일, 3=2박3일) ────────────────────────
        @JsonProperty("tripDays")
        Integer tripDays,

        String error
) {}
