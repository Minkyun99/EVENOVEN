package com.evenoven.api.auth.service;

import com.evenoven.api.auth.dto.response.KakaoTokenResponse;
import com.evenoven.api.auth.dto.response.KakaoUserInfoResponse;
import com.evenoven.api.auth.dto.response.TokenPairResponse;
import com.evenoven.api.auth.entity.OAuthProvider;
import com.evenoven.api.user.entity.User;
import com.evenoven.api.user.repository.UserRepository;
import com.evenoven.api.user.service.RandomNicknameService;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
public class KakaoAuthService {

    private final KakaoApiClient kakaoApiClient;
    private final UserRepository userRepository;
    private final TokenService tokenService;
    private final RefreshTokenService refreshTokenService;
    private final RandomNicknameService randomNicknameService;

    @Transactional
    public TokenPairResponse login(String code) {
        KakaoTokenResponse kakaoToken = kakaoApiClient.getToken(code);
        KakaoUserInfoResponse kakaoUser = kakaoApiClient.getUserInfo(kakaoToken.accessToken());

        String oauthProviderId = String.valueOf(kakaoUser.id());

        User user = userRepository.findByOauthProviderAndOauthProviderId(
                OAuthProvider.KAKAO,
                oauthProviderId
        )
                .orElseGet(() -> registerKakaoUser(oauthProviderId));

        String accessToken = tokenService.createAccessToken(user.getId());
        String refreshToken = tokenService.createRefreshToken(user.getId());

        refreshTokenService.save(user.getId(), refreshToken);

        return TokenPairResponse.of(accessToken, refreshToken);
    }

    private User registerKakaoUser(String oauthProviderId) {
        String nickname = randomNicknameService.generateUniqueNickname();

        User user = User.builder()
                .oauthProvider(OAuthProvider.KAKAO)
                .oauthProviderId(oauthProviderId)
                .nickname(nickname)
                .build();

        return userRepository.save(user);
    }
}
