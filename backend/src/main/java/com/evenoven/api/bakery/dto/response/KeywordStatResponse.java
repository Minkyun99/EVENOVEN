package com.evenoven.api.bakery.dto.response;

import lombok.Builder;

@Builder
public record KeywordStatResponse(
        Integer posCount,
        Double ratio
) {
}
