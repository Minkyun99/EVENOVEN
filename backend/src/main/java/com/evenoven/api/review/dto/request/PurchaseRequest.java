package com.evenoven.api.review.dto.request;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

@Schema(description = "리뷰 내 구매 항목 정보")
public record PurchaseRequest(

        @NotBlank
        @Schema(
                description = "구매한 메뉴명",
                example = "소금빵"
        )
        String name,

        @NotNull
        @Min(0)
        @Schema(
                description = "가격(원)",
                example = "3500",
                minimum = "0"
        )
        Integer price
) {
}