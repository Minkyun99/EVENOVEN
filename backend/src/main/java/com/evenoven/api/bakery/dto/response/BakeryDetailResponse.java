package com.evenoven.api.bakery.dto.response;

import io.swagger.v3.oas.annotations.media.ArraySchema;
import io.swagger.v3.oas.annotations.media.Schema;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.UUID;

@Schema(description = "빵집 상세 정보")
public record BakeryDetailResponse(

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
                description = "지번 주소",
                example = "서울 성동구 성수동1가 123-4"
        )
        String jibunAddress,

        @Schema(
                description = "연락처",
                example = "02-123-4567"
        )
        String phone,

        @Schema(
                description = "URL",
                example = "https://place.naver.com/restaurant/123456"
        )
        String url,

        @Schema(
                description = "빵집 리뷰 크롤링 폴더명(슬러그)",
                example = "mongsim_bakery_seongsu"
        )
        String slugEn,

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

        @Schema(description = "영업시간")
        BusinessHoursResponse businessHours,

        @Schema(
                description = "대기시간 예측(분 단위)",
                example = "15"
        )
        Integer waitingPredictionMinutes,

        @Schema(
                description = "별점",
                example = "4.7"
        )
        Double rating,

        @ArraySchema(
                schema = @Schema(example = "소금빵"),
                arraySchema = @Schema(description = "빵집 핵심 키워드 목록")
        )
        List<String> keywords,

        @Schema(
                description = "키워드별 상세 설명",
                example = "{\"소금빵\":\"버터 풍미\",\"크루아상\":\"겉바속촉\"}"
        )
        Map<String, String> keywordDetails,

        @Schema(
                description = "생성일",
                example = "2026-03-06T10:00:00"
        )
        LocalDateTime createdAt,

        @Schema(
                description = "수정일",
                example = "2026-03-06T10:20:00"
        )
        LocalDateTime updatedAt
) {
}