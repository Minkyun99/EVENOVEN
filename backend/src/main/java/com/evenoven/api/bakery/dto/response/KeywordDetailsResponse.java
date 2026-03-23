package com.evenoven.api.bakery.dto.response;

import io.swagger.v3.oas.annotations.media.ArraySchema;
import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Builder;

import java.util.List;
import java.util.Map;

@Schema(description = "빵집 키워드 상세 분석 정보")
@Builder
public record KeywordDetailsResponse(

        @ArraySchema(schema = @Schema(description = "메뉴 라벨", example = "소금빵"))
        @Schema(description = "메뉴 관련 키워드 목록")
        List<String> menuLabels,

        @ArraySchema(schema = @Schema(description = "토핑 라벨", example = "버터"))
        @Schema(description = "토핑 관련 키워드 목록")
        List<String> toppingLabels,

        @ArraySchema(schema = @Schema(description = "맛 라벨", example = "달콤함"))
        @Schema(description = "맛 관련 키워드 목록")
        List<String> tasteLabels,

        @ArraySchema(schema = @Schema(description = "식감 라벨", example = "바삭함"))
        @Schema(description = "식감 관련 키워드 목록")
        List<String> textureLabels,

        @ArraySchema(schema = @Schema(description = "매장 라벨", example = "넓은 좌석"))
        @Schema(description = "매장 관련 키워드 목록")
        List<String> storeLabels,

        @ArraySchema(schema = @Schema(description = "대표 키워드", example = "소금빵"))
        @Schema(description = "최종 선정된 대표 키워드 목록")
        List<String> finalKeywords,

        @Schema(description = "키워드별 통계 맵(키워드명 → 통계)",
                example = "{\"소금빵\":{\"posCount\":42,\"ratio\":0.87},\"크루아상\":{\"posCount\":31,\"ratio\":0.79}}")
        Map<String, KeywordStatResponse> keywordStats

) {
}
