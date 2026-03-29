package com.evenoven.api.bakery.dto.response;

import com.evenoven.api.bakery.entity.Bakery;
import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Builder;

import java.util.UUID;

@Schema(description = "빵집 요약 정보(목록/검색용)")
@Builder
public record BakerySummaryResponse(

        @Schema(
                description = "빵집 ID(UUID)",
                example = "11111111-1111-1111-1111-111111111111"
        )
        UUID id,

        @Schema(
                description = "빵집 이름",
                example = "성심당 본점"
        )
        String name,

        @Schema(
                description = "빵집 슬러그(노출용 식별자)",
                example = "sungsimdang-main"
        )
        String slug,

        @Schema(
                description = "카테고리",
                example = "베이커리,카페"
        )
        String category,

        @Schema(
                description = "지역구",
                example = "중구"
        )
        String district,

        @Schema(
                description = "도로명 주소",
                example = "대전 중구 대종로 480"
        )
        String roadAddress,

        @Schema(
                description = "위도",
                example = "36.3277"
        )
        Double latitude,

        @Schema(
                description = "경도",
                example = "127.4275"
        )
        Double longitude,

        @Schema(
                description = "별점",
                example = "4.8"
        )
        Double rating
) {
    public static BakerySummaryResponse from(Bakery bakery) {
            return BakerySummaryResponse.builder()
                    .id(bakery.getId())
                    .name(bakery.getName())
                    .slug(bakery.getSlug())
                    .category(bakery.getCategory())
                    .district(bakery.getDistrict())
                    .roadAddress(bakery.getRoadAddress())
                    .latitude(bakery.getLatitude())
                    .longitude(bakery.getLongitude())
                    .rating(BakeryDetailResponse.calculateBakeryRating(bakery))
                    .build();
    }
}