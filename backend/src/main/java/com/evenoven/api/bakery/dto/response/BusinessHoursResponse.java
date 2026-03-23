package com.evenoven.api.bakery.dto.response;

import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Builder;

@Schema(description = "빵집 영업시간 정보")
@Builder
public record BusinessHoursResponse(

        @Schema(description = "월요일 영업시간", example = "09:00 - 21:00")
        String monday,

        @Schema(description = "화요일 영업시간", example = "09:00 - 21:00")
        String tuesday,

        @Schema(description = "수요일 영업시간", example = "09:00 - 21:00")
        String wednesday,

        @Schema(description = "목요일 영업시간", example = "09:00 - 21:00")
        String thursday,

        @Schema(description = "금요일 영업시간", example = "09:00 - 22:00")
        String friday,

        @Schema(description = "토요일 영업시간", example = "09:00 - 22:00")
        String saturday,

        @Schema(description = "일요일 영업시간", example = "10:00 - 20:00")
        String sunday

) {}
