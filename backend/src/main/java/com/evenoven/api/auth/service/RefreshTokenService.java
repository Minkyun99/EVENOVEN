package com.evenoven.api.auth.service;

import com.evenoven.api.auth.exception.AuthErrorCode;
import com.evenoven.api.auth.exception.AuthException;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import java.util.concurrent.TimeUnit;

@Service
@RequiredArgsConstructor
public class RefreshTokenService {
    // redis에 refresh token 저장 (userId -> refreshToken 형태)

    private static final String KEY_PREFIX = "refreshToken:";

    private final StringRedisTemplate redisTemplate;

    @Value("${jwt.refresh-token-expiration}")
    private long refreshTokenExpiration;

    public void save(Long userId, String refreshToken) {
        // redis 저장
        String key = generateKey(userId);
        redisTemplate.opsForValue().set(
                key,
                refreshToken,
                refreshTokenExpiration,
                TimeUnit.MILLISECONDS
        );
    }

    // 2. Redis 저장값과 비교
    public void validateRefreshToken(Long userId, String refreshToken) {
        String key = generateKey(userId);
        String storedRefreshToken = redisTemplate.opsForValue().get(key);

        if (storedRefreshToken == null) {
            throw new AuthException(AuthErrorCode.AUTH_EXPIRED_REFRESH_TOKEN);
        }

        if (!storedRefreshToken.equals(refreshToken)) {
            throw new AuthException(AuthErrorCode.AUTH_INVALID_REFRESH_TOKEN);
        }
    }

    public void delete(Long userId) {
        String key = generateKey(userId);
        redisTemplate.delete(key);
    }

    private String generateKey(Long userId) {
        return KEY_PREFIX + userId;
    }
}
