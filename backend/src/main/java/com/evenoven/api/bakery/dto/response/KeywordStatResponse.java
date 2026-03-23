package com.evenoven.api.bakery.dto.response;

import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Builder;

@Schema(description = "키워드별 통계 정보")
@Builder
public record KeywordStatResponse(

        @Schema(description = "긍정 언급 횟수", example = "42")
        Integer posCount,

        @Schema(description = "긍정 비율(0~1)", example = "0.87")
        Double ratio

) {
}
