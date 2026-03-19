package com.evenoven.api.review.domain;

import io.swagger.v3.oas.annotations.media.Schema;

@Schema(description = "대기시간 구간")
public enum WaitingTime {

    @Schema(description = "대기 없음")
    NONE,

    @Schema(description = "10분 미만")
    UNDER_10_MIN,

    @Schema(description = "10분 이상 30분 미만")
    MIN_10_TO_30,

    @Schema(description = "30분 이상 60분 미만")
    MIN_30_TO_60,

    @Schema(description = "60분 이상")
    OVER_60_MIN
}