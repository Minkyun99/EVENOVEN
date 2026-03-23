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
        String message,

        @Schema(
                description = "키워드 조건. 자연어 문자열 또는 구조화된 KeywordPayload 객체. 선택 사항.",
                example = "{\"region\":\"대전\",\"district\":\"중구\",\"startDate\":\"2026-03-23\",\"endDate\":\"2026-03-23\",\"keywords\":[\"소금빵\",\"크루아상\"],\"transport\":\"대중교통\"}",
                nullable = true
        )
        Object keyword

) {}