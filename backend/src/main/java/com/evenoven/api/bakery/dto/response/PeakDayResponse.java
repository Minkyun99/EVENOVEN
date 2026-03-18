package com.evenoven.api.bakery.dto.response;

import lombok.Builder;

@Builder
public record PeakDayResponse(
        String day,
        Double avgWait
) {
}
