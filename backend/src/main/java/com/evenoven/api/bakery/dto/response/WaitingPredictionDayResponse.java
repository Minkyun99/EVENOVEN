package com.evenoven.api.bakery.dto.response;

import lombok.Builder;

@Builder
public record WaitingPredictionDayResponse(
        Double predictedWaitMinutes
) {
}
