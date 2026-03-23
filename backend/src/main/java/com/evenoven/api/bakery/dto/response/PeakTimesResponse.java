package com.evenoven.api.bakery.dto.response;

import io.swagger.v3.oas.annotations.media.ArraySchema;
import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Builder;

import java.util.List;

@Schema(description = "혼잡도 피크 타임 정보")
@Builder
public record PeakTimesResponse(

        @ArraySchema(schema = @Schema(implementation = PeakDayResponse.class))
        @Schema(description = "가장 혼잡한 요일 목록")
        List<PeakDayResponse> busiestDays,

        @ArraySchema(schema = @Schema(implementation = PeakDayResponse.class))
        @Schema(description = "가장 한적한 요일 목록")
        List<PeakDayResponse> quietestDays

) {
}
