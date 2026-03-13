package com.evenoven.api.auth.entity;

import io.swagger.v3.oas.annotations.media.Schema;

@Schema(description = "지원하는 OAuth 제공자")
public enum OAuthProvider {
    KAKAO, GOOGLE, NAVER
}