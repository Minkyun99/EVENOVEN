package com.evenoven.api.auth.dto.response;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.swagger.v3.oas.annotations.media.Schema;

@Schema(description = "카카오 유저 정보 응답")
public record KakaoUserInfoResponse(
        Long id
) {
}
