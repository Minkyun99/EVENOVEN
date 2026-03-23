package com.evenoven.api.bakery.dto.response;

import com.evenoven.api.bakery.entity.Bakery;
import io.swagger.v3.oas.annotations.media.ArraySchema;
import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Builder;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.UUID;

@Schema(description = "빵집 상세 정보")
@Builder
public record BakeryDetailResponse(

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
                description = "지번 주소",
                example = "대전 중구 은행동 145-1"
        )
        String jibunAddress,

        @Schema(
                description = "연락처",
                example = "1588-8069"
        )
        String phone,

        @Schema(
                description = "URL",
                example = "https://place.naver.com/restaurant/11111111"
        )
        String url,

        @Schema(
                description = "빵집 리뷰 크롤링 폴더명(슬러그)",
                example = "sungsimdang-main"
        )
        String slug,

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

        @Schema(description = "영업시간")
        BusinessHoursResponse businessHours,

        @Schema(description = "대기시간 예측 종합 정보")
        WaitingPredictionResponse waitingPrediction,

        @Schema(
                description = "별점",
                example = "4.8"
        )
        Double rating,

        @Schema(description = "키워드별 상세 분석 정보")
        KeywordDetailsResponse keywordDetails,

        @Schema(
                description = "생성일",
                example = "2026-03-23T10:00:00"
        )
        LocalDateTime createdAt,

        @Schema(
                description = "수정일",
                example = "2026-03-23T10:20:00"
        )
        LocalDateTime updatedAt
) {
        public static Double calculateBakeryRating(Bakery bakery) {

                double sum = 0.0;
                int count = 0;

                if (bakery.getTextRate() != null) {
                        sum += bakery.getTextRate();
                        count++;
                }

                if (bakery.getFloatRate() != null) {
                        sum += bakery.getFloatRate();
                        count++;
                }

                if (bakery.getUserRate() != null) {
                        sum += bakery.getUserRate();
                        count++;
                }

                if (count == 0) {
                        return 0.0;
                }

                return Math.round((sum / count) * 10) / 10.0;  // 소수점 1자리
        }
}