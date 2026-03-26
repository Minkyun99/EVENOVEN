package com.evenoven.api.auth.dto.request;

public record TestLoginRequest(
        Long userId,
        String secret
) {
}
