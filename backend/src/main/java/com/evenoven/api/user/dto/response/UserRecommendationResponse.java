package com.evenoven.api.user.dto.response;

import com.evenoven.api.bakery.dto.response.BakerySummaryResponse;
import io.swagger.v3.oas.annotations.media.ArraySchema;
import io.swagger.v3.oas.annotations.media.Schema;

import java.util.List;

@Schema(description = "유저 취향 기반 빵집 추천 응답")
public record UserRecommendationResponse(

        @ArraySchema(schema = @Schema(implementation = BakerySummaryResponse.class))
        @Schema(description = "추천 빵집 목록 (최대 3개, preferenceKeywords 기반 랜덤 선정)")
        List<BakerySummaryResponse> bakeries

) {}
