package com.evenoven.api.review.dto.response;

import com.evenoven.api.review.domain.WaitingTime;
import com.evenoven.api.review.dto.request.PurchaseRequest;
import io.swagger.v3.oas.annotations.media.ArraySchema;
import io.swagger.v3.oas.annotations.media.Schema;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.UUID;

@Schema(description = "리뷰 응답")
public record ReviewResponse(

        @Schema(
                description = "리뷰 ID",
                example = "101"
        )
        Long reviewId,

        @Schema(
                description = "빵집 ID(UUID)",
                example = "11111111-1111-1111-1111-111111111111"
        )
        UUID bakeryId,

        @Schema(
                description = "빵집 이름",
                example = "성심당 본점"
        )
        String bakeryName,

        @Schema(
                description = "작성자 유저 ID (탈퇴한 경우 null)",
                example = "12",
                nullable = true
        )
        Long userId,

        @Schema(
                description = "작성자 닉네임 (탈퇴한 경우 '알 수 없음')",
                example = "빵순이"
        )
        String userNickname,

        @Schema(
                description = "평점(0~5)",
                example = "5"
        )
        Integer rating,

        @Schema(
                description = "리뷰 내용",
                example = "소금빵이 정말 바삭하고 버터 풍미가 좋아요."
        )
        String content,

        @Schema(
                description = "방문일",
                example = "2026-03-23",
                type = "string",
                format = "date"
        )
        LocalDate visitDate,

        @Schema(
                description = "대기시간 구간",
                example = "UNDER_10_MIN",
                implementation = WaitingTime.class
        )
        WaitingTime waitingTime,

        @ArraySchema(
                schema = @Schema(implementation = PurchaseRequest.class),
                arraySchema = @Schema(description = "구매 항목/가격 목록")
        )
        List<PurchaseRequest> purchases,

        @ArraySchema(
                schema = @Schema(
                        description = "리뷰 이미지 URL",
                        example = "https://cdn.evenoven.com/review/101-1.jpg"
                ),
                arraySchema = @Schema(description = "리뷰 이미지 URL 목록")
        )
        List<String> imageUrls,

        @Schema(
                description = "작성 시간",
                example = "2026-03-23T10:15:30"
        )
        LocalDateTime createdAt,

        @Schema(
                description = "수정 시간",
                example = "2026-03-23T10:20:00"
        )
        LocalDateTime updatedAt
) {
}