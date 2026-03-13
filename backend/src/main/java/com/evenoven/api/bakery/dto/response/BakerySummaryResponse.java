package com.evenoven.api.bakery.dto.response;

import io.swagger.v3.oas.annotations.media.Schema;

import java.util.UUID;

@Schema(description = "빵집 요약 정보(목록/검색용)")
public record BakerySummaryResponse(

        @Schema(
                description = "빵집 ID(UUID)",
                example = "550e8400-e29b-41d4-a716-446655440000"
        )
        UUID id,

        @Schema(
                description = "빵집 이름",
                example = "몽심 베이커리"
        )
        String name,

        @Schema(
                description = "카테고리",
                example = "카페,디저트"
        )
        String category,

        @Schema(
                description = "지역구",
                example = "성동구"
        )
        String district,

        @Schema(
                description = "도로명 주소",
                example = "서울 성동구 성수이로 123"
        )
        String roadAddress,

        @Schema(
                description = "위도",
                example = "37.5445"
        )
        Double latitude,

        @Schema(
                description = "경도",
                example = "127.0557"
        )
        Double longitude,

        @Schema(
                description = "별점",
                example = "4.7"
        )
        Double rating
) {
}