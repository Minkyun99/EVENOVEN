package com.evenoven.api.bakery.dto.response;

import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Builder;

@Schema(description = "요일별 대기시간 예측 정보")
@Builder
public record WaitingPredictionDayResponse(

        @Schema(description = "예측 대기시간(분)", example = "15.0")
        Double predictedWaitMinutes

) {
}
