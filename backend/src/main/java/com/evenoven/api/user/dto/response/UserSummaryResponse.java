package com.evenoven.api.user.dto.response;

import io.swagger.v3.oas.annotations.media.Schema;

@Schema(description = "유저 요약 정보(검색/목록용)")
public record UserSummaryResponse(

        @Schema(description = "유저 ID", example = "25")
        Long userId,

        @Schema(description = "닉네임", example = "소금빵헌터")
        String nickname
) {}