package com.evenoven.api.bakery.dto.response;

import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Builder;

@Schema(description = "방문 추천 정보")
@Builder
public record RecommendationResponse(

        @Schema(description = "추천 타입", example = "BEST_DAY")
        String type,

        @Schema(description = "추천 메시지", example = "화요일에 방문하면 대기시간이 가장 짧아요.")
        String message,

        @Schema(description = "추천 요일", example = "화요일")
        String day,

        @Schema(description = "우선순위(낮을수록 우선)", example = "1")
        Integer priority

) {
}
