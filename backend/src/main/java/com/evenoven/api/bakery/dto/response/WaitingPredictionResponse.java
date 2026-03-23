package com.evenoven.api.bakery.dto.response;

import io.swagger.v3.oas.annotations.media.ArraySchema;
import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Builder;

import java.util.List;
import java.util.Map;

@Schema(description = "대기시간 예측 종합 정보")
@Builder
public record WaitingPredictionResponse(

        @Schema(description = "요일별 대기시간 예측 맵(요일명 → 예측 정보)")
        Map<String, WaitingPredictionDayResponse> predictions,

        @Schema(description = "혼잡도 피크 타임 정보")
        PeakTimesResponse peakTimes,

        @ArraySchema(schema = @Schema(implementation = RecommendationResponse.class))
        @Schema(description = "방문 추천 목록")
        List<RecommendationResponse> recommendations

) {
}
