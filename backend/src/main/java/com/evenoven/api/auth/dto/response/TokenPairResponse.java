package com.evenoven.api.auth.dto.response;

import io.swagger.v3.oas.annotations.media.Schema;

@Schema(description = "토큰 쌍 응답(로그인/재발급 결과)")
public record TokenPairResponse(

        @Schema(description = "액세스 토큰", example = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.access")
        String accessToken,

        @Schema(description = "리프레시 토큰", example = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.refresh")
        String refreshToken

) {
        public static TokenPairResponse of(String accessToken, String  refreshToken) {
                return new TokenPairResponse(accessToken, refreshToken);
        }
}