package com.evenoven.api.bakery.dto.response;

import lombok.Builder;

import java.util.List;

@Builder
public record PeakTimesResponse(
        List<PeakDayResponse> busiestDays,
        List<PeakDayResponse> quietestDays
) {
}
