package com.evenoven.api.auth.controller;

import com.evenoven.api.auth.entity.OAuthProvider;
import com.evenoven.api.auth.dto.request.OAuthLoginRequest;
import com.evenoven.api.auth.dto.request.TestLoginRequest;
import com.evenoven.api.auth.dto.request.TokenRefreshRequest;
import com.evenoven.api.auth.dto.response.TokenPairResponse;
import com.evenoven.api.auth.service.AuthService;
import com.evenoven.api.auth.service.TokenService;
import com.evenoven.api.global.response.ApiResponse;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@Tag(name = "Auth", description = "인증 API")
@RestController
@RequiredArgsConstructor
@RequestMapping("/api/v1/auth")
public class AuthController {

    private final AuthService authService;

    @Operation(
            summary = "소셜 로그인", description = """
            OAuth provider(예: Kakao)를 이용해 로그인 또는 회원가입을 진행합니다.
                        
            ### 제약사항
            - provider는 지원되는 OAuth provider여야 합니다.
            - OAuth 인가 코드(code)가 필요합니다.
            - redirectUri는 서버에 설정된 값을 사용합니다.
                        
            ### 동작 정책
            - 로그인 성공 시 Access Token / Refresh Token을 발급합니다.
            - 새로고침 시 Access Token 만료 여부에 따라 Refresh Token 재발급 플로우를 사용할 수 있습니다.
                        
            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 400 | AUTH_INVALID_REQUEST | OAuth 요청 파라미터 오류 |
            | 401 | AUTH_INVALID_OAUTH_TOKEN | OAuth 토큰 검증 실패 |
            | 404 | AUTH_PROVIDER_NOT_SUPPORTED | 지원하지 않는 provider |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """
    )
    @PostMapping("/oauth/{provider}")
    public ResponseEntity<ApiResponse<TokenPairResponse>> loginWithOAuthProvider(
            @Parameter(description = "OAuth 제공자", example = "kakao")
            @PathVariable String provider,
            @Valid @RequestBody OAuthLoginRequest request
    ) {

        OAuthProvider oAuthProvider = OAuthProvider.valueOf(provider.toUpperCase());

        TokenPairResponse response = authService.login(oAuthProvider, request);

        return ResponseEntity.ok(
                ApiResponse.success("로그인에 성공했습니다.", response)
        );
    }

    @Operation(summary = "AccessToken 재발급", description = """
            Refresh Token을 이용해 새로운 Access Token을 발급합니다.
                        
            ### 제약사항
            - refreshToken이 필요합니다.
            - refreshToken이 유효해야 합니다.
                        
            ### 동작 정책
            - Access Token 만료 시 호출할 수 있습니다.
            - 세션/대화 맥락 복원이 필요한 경우, 서버는 저장된 요약 맥락을 기반으로 상태를 복원할 수 있습니다.
                        
            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 400 | AUTH_INVALID_REFRESH_TOKEN | 유효하지 않은 Refresh Token |
            | 401 | AUTH_EXPIRED_REFRESH_TOKEN | 만료된 Refresh Token |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @PostMapping("/token/refresh")
    public ResponseEntity<ApiResponse<TokenPairResponse>> refreshAccessToken(
            @RequestBody TokenRefreshRequest request
    ) {

        TokenPairResponse response = authService.refresh(request);

        return ResponseEntity.ok(
                ApiResponse.success("Access Token 재발급에 성공했습니다.", response)
        );
    }

    @Operation(summary = "테스트 로그인", description = "데모용 테스트 계정 로그인 (시크릿 키 필요)")
    @PostMapping("/test-login")
    public ResponseEntity<ApiResponse<TokenPairResponse>> testLogin(
            @RequestBody TestLoginRequest request
    ) {
        TokenPairResponse response = authService.testLogin(request);
        return ResponseEntity.ok(ApiResponse.success("테스트 로그인에 성공했습니다.", response));
    }

    @Operation(summary = "데모 로그인 리다이렉트", description = "브라우저에서 접근 시 데모 계정으로 로그인된 프론트엔드로 리다이렉트")
    @GetMapping("/demo-login")
    public ResponseEntity<Void> demoRedirectLogin(@RequestParam String secret) {
        String redirectUrl = authService.demoRedirectLogin(secret);
        HttpHeaders headers = new HttpHeaders();
        headers.add(HttpHeaders.LOCATION, redirectUrl);
        return ResponseEntity.status(HttpStatus.FOUND).headers(headers).build();
    }

    @SecurityRequirement(name = "bearerAuth")
    @Operation(summary = "로그아웃", description = """
            현재 로그인한 사용자를 로그아웃 처리합니다.
                        
            ### 제약사항
            - 인증이 필요합니다.
                        
            ### 동작 정책
            - 서버는 Refresh Token을 무효화합니다.
            - 대화 요약/장기 기억이 필요한 경우 서버 정책에 따라 저장소에 반영될 수 있습니다.
                        
            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 401 | AUTH_UNAUTHORIZED | 인증이 필요합니다. |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @SecurityRequirement(name = "bearerAuth")
    @PostMapping("/logout")
    public ResponseEntity<ApiResponse<Void>> logout(
            @RequestAttribute("userId") Long userId
    ) {
        authService.logout(userId);

        return ResponseEntity.ok(
                ApiResponse.success("로그아웃에 성공했습니다.", (Void) null)
        );
    }
}
