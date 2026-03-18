package com.evenoven.api.bakery.dto.response;

import lombok.Builder;

import java.util.List;
import java.util.Map;

@Builder
public record WaitingPredictionResponse(
    Map<String, WaitingPredictionDayResponse> predictions,
    PeakTimesResponse peakTimes,
    List<RecommendationResponse> recommendations
) {
}
