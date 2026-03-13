package com.evenoven.api.auth.dto.request;

import io.swagger.v3.oas.annotations.media.Schema;

@Schema(description = "액세스 토큰 재발급 요청")
public record TokenRefreshRequest(

        @Schema(description = "리프레시 토큰", example = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.refresh")
        String refreshToken
) {
}
