package com.evenoven.api.chat.dto.request;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.swagger.v3.oas.annotations.media.Schema;

import java.util.List;

@Schema(description = "키워드 검색 조건 (구조화 형태)")
public record KeywordPayload(

        @Schema(description = "지역", example = "서울")
        String region,

        @Schema(description = "구/군", example = "성동구")
        String district,

        @JsonProperty("startDate")
        @Schema(description = "여행 시작일 (YYYY-MM-DD)", example = "2026-03-23")
        String startDate,

        @JsonProperty("endDate")
        @Schema(description = "여행 종료일 (YYYY-MM-DD)", example = "2026-03-24")
        String endDate,

        @Schema(description = "사용자 선택 키워드 목록", example = "[\"크루아상\", \"소금빵\"]")
        List<String> keywords,

        @Schema(description = "이동 수단", example = "대중교통")
        String transport

) {}
