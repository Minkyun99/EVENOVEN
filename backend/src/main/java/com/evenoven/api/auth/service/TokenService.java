package com.evenoven.api.auth.service;

import com.evenoven.api.auth.exception.AuthErrorCode;
import com.evenoven.api.auth.exception.AuthException;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.ExpiredJwtException;
import io.jsonwebtoken.JwtException;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;
import jakarta.annotation.PostConstruct;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.nio.charset.StandardCharsets;
import java.security.Key;
import java.util.Date;

@Service
public class TokenService {
    // jwt, redis 토큰 관련 로직
    //    로그인 성공
    //   ↓
    //    Access Token 생성
    //    Refresh Token 생성
    //   ↓
    //    클라이언트 저장
    //
    //    요청 시
    //   ↓
    //    Access Token 검증
    //   ↓
    //    userId 추출 → 인증 처리
    //
    //    만료 시
    //   ↓
    //    Refresh Token으로 재발급

    @Value("${jwt.secret}")
    private String secretKey;

    @Value("${jwt.access-token-expiration}")
    private long accessTokenExpiration;

    @Value("${jwt.refresh-token-expiration}")
    private long refreshTokenExpiration;

    private Key signingKey;

    @PostConstruct
    public void init() {
        // 문자열 secretKey → JWT 서명용 Key로 변환
        this.signingKey = Keys.hmacShaKeyFor(secretKey.getBytes(StandardCharsets.UTF_8));
    }

    public String createAccessToken(Long userId) {
        // 로그인 성공 시 Access Token 생성
        Date now = new Date();
        Date expiry = new Date(now.getTime() + accessTokenExpiration);

        return Jwts.builder()
                .subject(String.valueOf(userId))
                .claim("type", "access")
                .issuedAt(now)
                .expiration(expiry)
                .signWith(signingKey)
                .compact();
    }


    public String createRefreshToken(Long userId) {
        // access token 만료 시 재발급용 토큰 생성
        Date now = new Date();
        Date expiry = new Date(now.getTime() + refreshTokenExpiration);

        return Jwts.builder()
                .subject(String.valueOf(userId))
                .claim("type", "refresh")
                .issuedAt(now)
                .expiration(expiry)
                .signWith(signingKey)
                .compact();
    }

    public Long getUserIdFromRefreshToken(String refreshToken) {
        Claims claims = parseRefreshClaims(refreshToken);

        String tokenType = claims.get("type", String.class);
        if (!"refresh".equals(tokenType)) {
            throw new AuthException(AuthErrorCode.AUTH_INVALID_REFRESH_TOKEN);
        }

        try {
            return Long.valueOf(claims.getSubject());
        } catch (NumberFormatException e) {
            throw new AuthException(AuthErrorCode.AUTH_INVALID_REFRESH_TOKEN);
        }
    }

    public Long getUserIdFromAccessToken(String accessToken) {
        Claims claims = parseAccessClaims(accessToken);

        String tokenType = claims.get("type", String.class);
        if (!"access".equals(tokenType)) {
            throw new AuthException(AuthErrorCode.AUTH_INVALID_ACCESS_TOKEN);
        }

        try {
            return Long.valueOf(claims.getSubject());
        } catch (NumberFormatException e) {
            throw new AuthException(AuthErrorCode.AUTH_INVALID_ACCESS_TOKEN);
        }
    }

    public void validateAccessToken(String accessToken) {
        Claims claims = parseAccessClaims(accessToken);

        String tokenType = claims.get("type", String.class);
        if (!"access".equals(tokenType)) {
            throw new AuthException(AuthErrorCode.AUTH_INVALID_ACCESS_TOKEN);
        }
    }

    private Claims parseRefreshClaims(String token) {
        try {
            return Jwts.parser()
                    .verifyWith((javax.crypto.SecretKey) signingKey)
                    .build()
                    .parseSignedClaims(token)
                    .getPayload();
        } catch (ExpiredJwtException e) {
            throw new AuthException(AuthErrorCode.AUTH_EXPIRED_REFRESH_TOKEN);
        } catch (JwtException | IllegalArgumentException e) {
            throw new AuthException(AuthErrorCode.AUTH_INVALID_REFRESH_TOKEN);
        }
    }

    private Claims parseAccessClaims(String token) {
        try {
            return Jwts.parser()
                    .verifyWith((javax.crypto.SecretKey) signingKey)
                    .build()
                    .parseSignedClaims(token)
                    .getPayload();
        } catch (ExpiredJwtException e) {
            throw new AuthException(AuthErrorCode.AUTH_EXPIRED_ACCESS_TOKEN);
        } catch (JwtException | IllegalArgumentException e) {
            throw new AuthException(AuthErrorCode.AUTH_INVALID_ACCESS_TOKEN);
        }
    }
}
