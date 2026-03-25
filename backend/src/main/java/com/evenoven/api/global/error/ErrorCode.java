package com.evenoven.api.global.error;

import lombok.AllArgsConstructor;
import lombok.Getter;
import org.springframework.http.HttpStatus;

// 에러의 종류와 정보 모음집
@AllArgsConstructor
@Getter
public enum ErrorCode {

    /* =========================
     * COMMON
     * ========================= */
    COMMON_BAD_REQUEST(HttpStatus.BAD_REQUEST, "COMMON_BAD_REQUEST", "잘못된 요청입니다."),
    COMMON_VALIDATION_ERROR(HttpStatus.BAD_REQUEST, "COMMON_VALIDATION_ERROR", "요청 값이 올바르지 않습니다."),
    COMMON_TYPE_MISMATCH(HttpStatus.BAD_REQUEST, "COMMON_TYPE_MISMATCH", "요청 값의 타입이 올바르지 않습니다."),
    COMMON_INTERNAL_SERVER_ERROR(HttpStatus.INTERNAL_SERVER_ERROR, "COMMON_INTERNAL_SERVER_ERROR", "서버 내부 오류가 발생했습니다."),
    COMMON_DATABASE_ERROR(HttpStatus.INTERNAL_SERVER_ERROR, "COMMON_DATABASE_ERROR", "데이터베이스 처리 중 오류가 발생했습니다."),

    /* =========================
     * AUTH
     * ========================= */
    AUTH_UNAUTHORIZED(HttpStatus.UNAUTHORIZED, "AUTH_UNAUTHORIZED", "인증이 필요합니다."),
    AUTH_INVALID_TOKEN(HttpStatus.UNAUTHORIZED, "AUTH_INVALID_TOKEN", "유효하지 않은 토큰입니다."),
    AUTH_EXPIRED_TOKEN(HttpStatus.UNAUTHORIZED, "AUTH_EXPIRED_TOKEN", "토큰이 만료되었습니다."),
    AUTH_INVALID_REFRESH_TOKEN(HttpStatus.BAD_REQUEST, "AUTH_INVALID_REFRESH_TOKEN", "유효하지 않은 리프레시 토큰입니다."),
    AUTH_EXPIRED_REFRESH_TOKEN(HttpStatus.UNAUTHORIZED, "AUTH_EXPIRED_REFRESH_TOKEN", "리프레시 토큰이 만료되었습니다."),
    AUTH_INVALID_REQUEST(HttpStatus.BAD_REQUEST, "AUTH_INVALID_REQUEST", "OAuth 요청 파라미터가 올바르지 않습니다."),
    AUTH_INVALID_OAUTH_TOKEN(HttpStatus.UNAUTHORIZED, "AUTH_INVALID_OAUTH_TOKEN", "OAuth 토큰 검증에 실패했습니다."),
    AUTH_PROVIDER_NOT_SUPPORTED(HttpStatus.NOT_FOUND, "AUTH_PROVIDER_NOT_SUPPORTED", "지원하지 않는 OAuth 제공자입니다."),
    AUTH_FORBIDDEN(HttpStatus.FORBIDDEN, "AUTH_FORBIDDEN", "접근 권한이 없습니다."),

    /* =========================
     * USER
     * ========================= */
    USER_NOT_FOUND(HttpStatus.NOT_FOUND, "USER_NOT_FOUND", "존재하지 않는 사용자입니다."),
    USER_DELETED(HttpStatus.GONE, "USER_DELETED", "탈퇴한 사용자입니다."),

    /* =========================
     * BAKERY
     * ========================= */
    BAKERY_NOT_FOUND(HttpStatus.NOT_FOUND, "BAKERY_NOT_FOUND", "존재하지 않는 빵집입니다."),
    BAKERY_RATING_NOT_FOUND(HttpStatus.NOT_FOUND, "BAKERY_RATING_NOT_FOUND", "빵집 별점이 존재하지 않습니다."),

    /* =========================
     * ROUTE
     * ========================= */
    ROUTE_INVALID_REQUEST(HttpStatus.BAD_REQUEST, "ROUTE_INVALID_REQUEST", "루트 생성 또는 수정 요청이 올바르지 않습니다."),
    ROUTE_NOT_FOUND(HttpStatus.NOT_FOUND, "ROUTE_NOT_FOUND", "존재하지 않는 루트입니다."),
    ROUTE_FORBIDDEN(HttpStatus.FORBIDDEN, "ROUTE_FORBIDDEN", "해당 루트에 대한 권한이 없습니다."),

    /* =========================
     * REVIEW
     * ========================= */
    REVIEW_NOT_FOUND(HttpStatus.NOT_FOUND, "REVIEW_NOT_FOUND", "존재하지 않는 리뷰입니다."),
    REVIEW_FORBIDDEN(HttpStatus.FORBIDDEN, "REVIEW_FORBIDDEN", "해당 리뷰에 대한 권한이 없습니다."),
    REVIEW_INVALID_RATING(HttpStatus.BAD_REQUEST, "REVIEW_INVALID_RATING", "평점은 0 이상 5 이하만 가능합니다."),
    REVIEW_CONTENT_TOO_LONG(HttpStatus.BAD_REQUEST, "REVIEW_CONTENT_TOO_LONG", "리뷰 내용은 500자를 초과할 수 없습니다."),
    REVIEW_INVALID_VISIT_DATE(HttpStatus.BAD_REQUEST, "REVIEW_INVALID_VISIT_DATE", "방문일 형식이 올바르지 않습니다."),
    REVIEW_INVALID_WAITING_TIME(HttpStatus.BAD_REQUEST, "REVIEW_INVALID_WAITING_TIME", "대기시간 값이 올바르지 않습니다."),
    REVIEW_IMAGE_LIMIT_EXCEEDED(HttpStatus.BAD_REQUEST, "REVIEW_IMAGE_LIMIT_EXCEEDED", "리뷰 이미지는 최대 5개까지 첨부할 수 있습니다."),
    REVIEW_IMAGE_TOO_LARGE(HttpStatus.BAD_REQUEST, "REVIEW_IMAGE_TOO_LARGE", "리뷰 이미지 용량 제한을 초과했습니다."),

    /* =========================
     * CHAT
     * ========================= */
    CHAT_SESSION_NOT_FOUND(HttpStatus.NOT_FOUND, "CHAT_SESSION_NOT_FOUND", "존재하지 않는 채팅 세션입니다."),
    CHAT_GUEST_SESSION_NOT_FOUND(HttpStatus.NOT_FOUND, "CHAT_GUEST_SESSION_NOT_FOUND", "해당 게스트 세션을 찾을 수 없습니다."),
    CHAT_SESSION_ALREADY_CLAIMED(HttpStatus.CONFLICT, "CHAT_SESSION_ALREADY_CLAIMED", "이미 회원에게 귀속된 채팅 세션입니다."),
    CHAT_SESSION_ENDED(HttpStatus.BAD_REQUEST, "CHAT_SESSION_ENDED", "종료된 채팅 세션에는 메시지를 전송할 수 없습니다."),
    CHAT_SESSION_FORBIDDEN(HttpStatus.FORBIDDEN, "CHAT_SESSION_FORBIDDEN", "해당 채팅 세션에 접근할 권한이 없습니다."),
    CHAT_MESSAGE_TOO_LONG(HttpStatus.BAD_REQUEST, "CHAT_MESSAGE_TOO_LONG", "메시지는 최대 1000자까지 입력할 수 있습니다."),
    AI_SERVICE_UNAVAILABLE(HttpStatus.SERVICE_UNAVAILABLE, "AI_SERVICE_UNAVAILABLE", "AI 추천 서비스를 현재 사용할 수 없습니다."),

    /* =========================
     * SEARCH
     * ========================= */
    SEARCH_INVALID_KEYWORD(HttpStatus.BAD_REQUEST, "SEARCH_INVALID_KEYWORD", "검색어 형식이 올바르지 않습니다."),

    /* =========================
     * FILE / EXTERNAL
     * ========================= */
    FILE_TOO_LARGE(HttpStatus.PAYLOAD_TOO_LARGE, "FILE_TOO_LARGE", "파일 크기가 허용 범위를 초과했습니다."),
    EXTERNAL_API_ERROR(HttpStatus.BAD_GATEWAY, "EXTERNAL_API_ERROR", "외부 API 호출 중 오류가 발생했습니다."),
    TIMEOUT_ERROR(HttpStatus.GATEWAY_TIMEOUT, "TIMEOUT_ERROR", "외부 API 응답 시간이 초과되었습니다.");

    private final HttpStatus status;
    private final String code;
    private final String message;
}