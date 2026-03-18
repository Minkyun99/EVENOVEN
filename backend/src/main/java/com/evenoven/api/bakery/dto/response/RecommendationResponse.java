package com.evenoven.api.bakery.dto.response;

import lombok.Builder;

@Builder
public record RecommendationResponse(
        String type,
        String message,
        String day,
        Integer priority
) {
}
