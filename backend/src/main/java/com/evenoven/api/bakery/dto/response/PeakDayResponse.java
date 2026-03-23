package com.evenoven.api.bakery.dto.response;

import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Builder;

@Schema(description = "요일별 혼잡도 정보")
@Builder
public record PeakDayResponse(

        @Schema(description = "요일명", example = "토요일")
        String day,

        @Schema(description = "평균 대기시간(분)", example = "28.5")
        Double avgWait

) {
}
