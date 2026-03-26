package com.evenoven.api.chat.controller;

import com.evenoven.api.chat.dto.request.ChatMessageRequest;
import com.evenoven.api.chat.dto.request.ChatSessionClaimRequest;
import com.evenoven.api.chat.dto.request.ChatSessionCreateRequest;
import com.evenoven.api.chat.dto.response.ChatHistoryPageResponse;
import com.evenoven.api.chat.dto.response.ChatMessageResponse;
import com.evenoven.api.chat.dto.response.ChatMessageSendResponse;
import com.evenoven.api.chat.dto.response.ChatSessionClaimResponse;
import com.evenoven.api.chat.dto.response.ChatSessionCreateResponse;
import com.evenoven.api.chat.dto.response.ChatSessionResponse;
import com.evenoven.api.chat.service.ChatSessionService;
import com.evenoven.api.global.error.ErrorCode;
import com.evenoven.api.global.exception.CustomException;
import com.evenoven.api.global.response.ApiResponse;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.util.UUID;

@Tag(name = "Chat", description = "챗봇 API")
@RestController
@RequiredArgsConstructor
@RequestMapping("/api/v1/chat")
public class ChatController {

    private final ChatSessionService chatSessionService;

    @Operation(
            summary = "채팅 세션 생성/조회",
            description = """
                    채팅 세션을 생성하거나 기존 활성 세션을 반환합니다.

                    ### 동작 정책
                    - **로그인 상태**: userId 기준으로 활성 세션 조회. 없으면 새로 생성.
                    - **게스트 상태**: guestSessionKey 기준으로 활성 세션 조회. 없으면 새로 생성.

                    ### 에러 코드
                    | HTTP 상태 | 에러 코드 | 설명 |
                    |---|---|---|
                    | 400 | COMMON_BAD_REQUEST | 게스트인데 guestSessionKey 없음 |
                    | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
                    """
    )
    @PostMapping("/sessions")
    public ResponseEntity<ApiResponse<ChatSessionCreateResponse>> createChatSession(
            @RequestAttribute(value = "userId", required = false) Long userId,
            @RequestBody(required = false) ChatSessionCreateRequest request
    ) {
        UUID guestSessionKey = request != null ? request.guestSessionKey() : null;
        ChatSessionCreateResponse response = chatSessionService.createOrGetActiveSession(userId, guestSessionKey);
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @Operation(
            summary = "채팅 세션 상세 조회",
            description = """
                    특정 채팅 세션의 메타 정보와 전체 대화 목록을 반환합니다.
                    RDB(이전 soft-end 플러시)와 Redis(현재 세션) 메시지를 합산해서 반환합니다.

                    ### 에러 코드
                    | HTTP 상태 | 에러 코드 | 설명 |
                    |---|---|---|
                    | 404 | CHAT_SESSION_NOT_FOUND | 존재하지 않는 채팅 세션 |
                    """
    )
    @GetMapping("/sessions/{sessionId}")
    public ResponseEntity<ApiResponse<ChatSessionResponse>> getChatSession(
            @Parameter(description = "채팅 세션 ID(UUID)", example = "3fa85f64-5717-4562-b3fc-2c963f66afa6")
            @PathVariable UUID sessionId
    ) {
        ChatSessionResponse response = chatSessionService.getSession(sessionId);
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @Operation(
            summary = "채팅 히스토리 페이징 조회",
            description = """
                    채팅 세션의 메시지 목록을 페이징으로 조회합니다.
                    RDB(이전 soft-end 플러시)와 Redis(현재 세션) 메시지를 합산한 후 페이징을 적용합니다.

                    ### 동작 정책
                    - sessionId를 알고 있으면 게스트/회원 구분 없이 조회 가능합니다.
                    - 기본 size는 100이며, 오래된 메시지부터 오름차순으로 반환합니다.

                    ### 에러 코드
                    | HTTP 상태 | 에러 코드 | 설명 |
                    |---|---|---|
                    | 404 | CHAT_SESSION_NOT_FOUND | 존재하지 않는 채팅 세션 |
                    """
    )
    @GetMapping("/sessions/{sessionId}/history")
    public ResponseEntity<ApiResponse<ChatHistoryPageResponse>> getChatHistory(
            @Parameter(description = "채팅 세션 ID(UUID)", example = "3fa85f64-5717-4562-b3fc-2c963f66afa6")
            @PathVariable UUID sessionId,

            @Parameter(description = "페이지 번호 (0부터 시작)", example = "0")
            @RequestParam(defaultValue = "0") int page,

            @Parameter(description = "페이지당 메시지 수 (기본 100)", example = "100")
            @RequestParam(defaultValue = "100") int size
    ) {
        ChatHistoryPageResponse response = chatSessionService.getHistory(sessionId, page, size);
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @Operation(
            summary = "메시지 전송 (추천 요청)",
            description = """
                    채팅 세션에 메시지를 전송하여 빵집 추천을 요청합니다.
                    메시지는 Redis에 임시 저장되며, soft-end 시 RDB로 플러시됩니다.

                    ### 제약사항
                    - message는 최대 1000자입니다.

                    ### 에러 코드
                    | HTTP 상태 | 에러 코드 | 설명 |
                    |---|---|---|
                    | 400 | CHAT_MESSAGE_TOO_LONG | 메시지 길이 초과 |
                    | 404 | CHAT_SESSION_NOT_FOUND | 채팅 세션 없음 |
                    | 503 | AI_SERVICE_UNAVAILABLE | AI 추천 서비스 오류 |
                    """
    )
    @PostMapping("/sessions/{sessionId}/messages")
    public ResponseEntity<ApiResponse<ChatMessageSendResponse>> sendChatMessage(
            @RequestAttribute(value = "userId", required = false) Long userId,

            @Parameter(description = "채팅 세션 ID(UUID)", example = "3fa85f64-5717-4562-b3fc-2c963f66afa6")
            @PathVariable UUID sessionId,

            @Valid @RequestBody ChatMessageRequest request
    ) {
        ChatMessageSendResponse response = chatSessionService.sendMessage(sessionId, userId, request.message(), request.keyword());
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @SecurityRequirement(name = "bearerAuth")
    @Operation(
            summary = "채팅 Soft-end (메시지 영구 저장, 세션 유지)",
            description = """
                    Redis에 임시 저장된 메시지를 RDB로 플러시하고, 단기 메모리를 longMemorySummary에 반영합니다.
                    세션 상태는 ACTIVE로 유지됩니다.

                    ### 동작 정책
                    - 프론트엔드가 원하는 타이밍에 호출합니다 (예: 채팅방 나가기 버튼 클릭 시).
                    - 게스트 세션도 소프트 종료 가능합니다.

                    ### 에러 코드
                    | HTTP 상태 | 에러 코드 | 설명 |
                    |---|---|---|
                    | 403 | CHAT_SESSION_FORBIDDEN | 세션 소유자 불일치 |
                    | 404 | CHAT_SESSION_NOT_FOUND | 존재하지 않는 채팅 세션 |
                    | 409 | CHAT_SESSION_ENDED | 이미 종료된 세션 |
                    """
    )
    @PostMapping("/sessions/{sessionId}/soft-end")
    public ResponseEntity<ApiResponse<Void>> softEndChatSession(
            @RequestAttribute(value = "userId", required = false) Long userId,

            @Parameter(description = "채팅 세션 ID(UUID)", example = "3fa85f64-5717-4562-b3fc-2c963f66afa6")
            @PathVariable UUID sessionId
    ) {
        chatSessionService.softEndSession(sessionId, userId);
        return ResponseEntity.ok(ApiResponse.success(null));
    }

    @SecurityRequirement(name = "bearerAuth")
    @Operation(
            summary = "키워드 업데이트 (AI 프록시)",
            description = """
                    AI 서버의 키워드 업데이트 API를 프록시로 호출합니다.
                    프론트엔드가 원하는 타이밍에 호출합니다.

                    ### 에러 코드
                    | HTTP 상태 | 에러 코드 | 설명 |
                    |---|---|---|
                    | 401 | AUTH_UNAUTHORIZED | 인증 필요 |
                    """
    )
    @PostMapping("/keyword-update")
    public ResponseEntity<ApiResponse<Void>> updateKeyword(
            @RequestAttribute(value = "userId", required = false) Long userId
    ) {
        if (userId == null) {
            throw new CustomException(ErrorCode.AUTH_UNAUTHORIZED);
        }
        chatSessionService.updateKeyword(userId);
        return ResponseEntity.ok(ApiResponse.success(null));
    }

    @SecurityRequirement(name = "bearerAuth")
    @Operation(
            summary = "게스트 채팅 세션 귀속 (로그인 후 호출)",
            description = """
                    로그인 성공 직후, 게스트로 진행하던 채팅 세션을 현재 로그인한 회원에게 귀속합니다.

                    ### 동작 정책
                    - **기존 세션 없음**: 게스트 세션을 그대로 회원 세션으로 전환합니다. (`merged: false`)
                    - **기존 세션 있음**: 게스트 메시지를 기존 회원 세션 Redis에 병합하고, 게스트 세션은 종료합니다. (`merged: true`)
                    - 이후 채팅은 반환된 sessionId 기준으로 이어서 진행합니다.

                    ### 에러 코드
                    | HTTP 상태 | 에러 코드 | 설명 |
                    |---|---|---|
                    | 401 | AUTH_UNAUTHORIZED | 인증 필요 |
                    | 404 | USER_NOT_FOUND | 존재하지 않는 사용자 |
                    | 404 | CHAT_GUEST_SESSION_NOT_FOUND | 해당 게스트 세션 없음 |
                    | 409 | CHAT_SESSION_ALREADY_CLAIMED | 이미 귀속된 세션 |
                    """
    )
    @PostMapping("/sessions/claim")
    public ResponseEntity<ApiResponse<ChatSessionClaimResponse>> claimGuestSession(
            @RequestAttribute(value = "userId", required = false) Long userId,
            @Valid @RequestBody ChatSessionClaimRequest request
    ) {
        if (userId == null) {
            throw new CustomException(ErrorCode.AUTH_UNAUTHORIZED);
        }
        ChatSessionClaimResponse response = chatSessionService.claimGuestSession(userId, request.guestSessionKey());
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @SecurityRequirement(name = "bearerAuth")
    @Operation(
            summary = "채팅 Hard-end (대화 완전 삭제)",
            description = """
                    채팅 세션을 종료하고 Redis 및 RDB의 대화 기록을 모두 삭제합니다.
                    longMemorySummary는 마지막 단기 메모리로 갱신됩니다.

                    ### 에러 코드
                    | HTTP 상태 | 에러 코드 | 설명 |
                    |---|---|---|
                    | 401 | AUTH_UNAUTHORIZED | 인증 필요 |
                    | 403 | CHAT_SESSION_FORBIDDEN | 세션 소유자 불일치 |
                    | 404 | CHAT_SESSION_NOT_FOUND | 존재하지 않는 채팅 세션 |
                    """
    )
    @DeleteMapping("/sessions/{sessionId}")
    public ResponseEntity<ApiResponse<Void>> deleteChatSession(
            @RequestAttribute(value = "userId", required = false) Long userId,

            @Parameter(description = "채팅 세션 ID(UUID)", example = "3fa85f64-5717-4562-b3fc-2c963f66afa6")
            @PathVariable UUID sessionId
    ) {
        chatSessionService.endSession(sessionId, userId);
        return ResponseEntity.ok(ApiResponse.success(null));
    }
}
