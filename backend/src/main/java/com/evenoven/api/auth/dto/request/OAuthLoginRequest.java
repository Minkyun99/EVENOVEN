package com.evenoven.api.auth.dto.request;

import jakarta.validation.constraints.NotBlank;
import io.swagger.v3.oas.annotations.media.Schema;

@Schema(description = "OAuth 로그인 요청")
public record OAuthLoginRequest(

        @NotBlank(message = "code는 필수입니다.")
        @Schema(description = "OAuth 인가 코드", example = "4/0AbCDefGhIjKlMnOpQrStUvWxYz")
        String code,

        @NotBlank(message = "redirectUri는 필수입니다.")
        @Schema(description = "리다이렉트 URI", example = "http://localhost:3000/oauth/callback/kakao")
        String redirectUri
) {
}
