package com.evenoven.api.bakery.dto.response;

import lombok.Builder;

import java.util.List;
import java.util.Map;

@Builder
public record KeywordDetailsResponse(
        List<String> menuLabels,
        List<String> toppingLabels,
        List<String> tasteLabels,
        List<String> textureLabels,
        List<String> storeLabels,
        List<String> finalKeywords,
        Map<String, KeywordStatResponse> keywordStats

        ) {
}
