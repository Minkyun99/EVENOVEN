package com.evenoven.api.auth.service;

import com.evenoven.api.auth.dto.request.OAuthLoginRequest;
import com.evenoven.api.auth.dto.request.TokenRefreshRequest;
import com.evenoven.api.auth.dto.response.TokenPairResponse;
import com.evenoven.api.auth.entity.OAuthProvider;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class AuthService {

    private final KakaoAuthService kakaoAuthService;
    private final TokenService tokenService;
    private final RefreshTokenService refreshTokenService;

    @Transactional
    public TokenPairResponse login(OAuthProvider provider, OAuthLoginRequest request) {
        return switch (provider) {
            case KAKAO -> kakaoAuthService.login(request.code());
            case NAVER, GOOGLE -> throw new IllegalArgumentException("아직 지원하지 않는 provider입니다.");
        };
    }

    @Transactional
    public TokenPairResponse refresh(TokenRefreshRequest request) {
        String refreshToken = request.refreshToken();

        // 1. refresh token 자체 검증 + userId 추출
        Long userId = tokenService.getUserIdFromRefreshToken(refreshToken);

        // 2. Redis 저장값과 비교
        refreshTokenService.validateRefreshToken(userId, refreshToken);

        // 3. 새 access token 발급
        String newAccessToken = tokenService.createAccessToken(userId);

        // 4. 현재는 refresh token 재사용
        String newRefreshToken = tokenService.createRefreshToken(userId);

        refreshTokenService.save(userId, newRefreshToken);

        return TokenPairResponse.of(newAccessToken, newRefreshToken);
    }

    @Transactional
    public void logout(Long userId) {
        // Redis에서 refresh token 삭제
        refreshTokenService.delete(userId);
    }

}
