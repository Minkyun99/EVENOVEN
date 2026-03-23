package com.evenoven.api.review.dto.request;

import com.evenoven.api.review.domain.WaitingTime;
import io.swagger.v3.oas.annotations.media.ArraySchema;
import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

import java.time.LocalDate;
import java.util.List;


@Schema(description = "리뷰 생성/수정 요청")
public record ReviewRequest(

        @NotNull(message = "rating은 필수입니다.")
        @Min(value = 0, message = "rating은 0 이상이어야 합니다.")
        @Max(value = 5, message = "rating은 5 이하여야 합니다.")
        @Schema(description = "평점(0~5)", example = "5", minimum = "0", maximum = "5")
        Integer rating,

        @NotBlank(message = "content는 필수입니다.")
        @Size(min = 1, max = 500, message = "content는 최소 1자 최대 500자입니다.")
        @Schema(description = "리뷰 내용", example = "소금빵이 정말 바삭하고 버터 풍미가 좋아요.", maxLength = 500)
        String content,

        @NotNull(message = "visitDate는 필수입니다.")
        @Schema(description = "방문일", example = "2026-03-23", format = "date")
        LocalDate visitDate,

        @NotNull(message = "waitingTime은 필수입니다.")
        @Schema(
                description = "대기시간 구간",
                allowableValues = {"NONE", "UNDER_10_MIN", "MIN_10_TO_30", "MIN_30_TO_60", "OVER_60_MIN"},
                example = "UNDER_10_MIN"
        )
        WaitingTime waitingTime,

        @ArraySchema(schema = @Schema(implementation = PurchaseRequest.class))
        @Schema(description = "구매 항목/가격 목록(선택)",
                example = "[{\"name\": \"소금빵\", \"price\": 3500}, {\"name\": \"크루아상\", \"price\": 4000}]")
        List<PurchaseRequest> purchases,

        @Size(max = 5, message = "imageUrls는 최대 5개까지 가능합니다.")
        @Schema(description = "프론트에서 Cloudinary 등 외부 스토리지에 업로드한 리뷰 이미지 URL 목록(최대 5개)",
                example = "[\"https://cdn.evenoven.com/review/101-1.jpg\"]")
        List<String> imageUrls
) {
}