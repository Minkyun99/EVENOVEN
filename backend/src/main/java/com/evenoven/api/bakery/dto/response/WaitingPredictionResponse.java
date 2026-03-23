package com.evenoven.api.bakery.dto.response;

import io.swagger.v3.oas.annotations.media.ArraySchema;
import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Builder;

import java.util.List;
import java.util.Map;

@Schema(description = "대기시간 예측 종합 정보")
@Builder
public record WaitingPredictionResponse(

        @Schema(description = "요일별 대기시간 예측 맵(요일명 → 예측 정보)",
                example = "{\"월요일\":{\"predictedWaitMinutes\":10.0},\"화요일\":{\"predictedWaitMinutes\":8.0},\"토요일\":{\"predictedWaitMinutes\":30.0}}")
        Map<String, WaitingPredictionDayResponse> predictions,

        @Schema(description = "혼잡도 피크 타임 정보",
                implementation = PeakTimesResponse.class)
        PeakTimesResponse peakTimes,

        @ArraySchema(schema = @Schema(implementation = RecommendationResponse.class))
        @Schema(description = "방문 추천 목록",
                example = "[{\"type\":\"BEST_DAY\",\"message\":\"화요일에 방문하면 대기시간이 가장 짧아요.\",\"day\":\"화요일\",\"priority\":1}]")
        List<RecommendationResponse> recommendations

) {
}
