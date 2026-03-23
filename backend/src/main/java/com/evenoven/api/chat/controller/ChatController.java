package com.evenoven.api.chat.controller;

import com.evenoven.api.chat.dto.request.ChatMessageRequest;
import com.evenoven.api.chat.dto.request.ChatSessionCreateRequest;
import com.evenoven.api.chat.dto.response.ChatMessageSendResponse;
import com.evenoven.api.chat.dto.response.ChatSessionCreateResponse;
import com.evenoven.api.chat.dto.response.ChatSessionResponse;
import com.evenoven.api.chat.service.ChatSessionService;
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

    @Operation(summary = "채팅 세션 생성", description = """
            사용자와 AI 추천 시스템 간의 채팅 세션을 생성합니다.

            ### 동작 정책
            - 대화 중 단기 맥락은 세션 단위로 관리됩니다.
            - 각 대화 턴 이후 단기 요약본이 생성되어 다음 질문 처리에 활용될 수 있습니다.

            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 401 | AUTH_UNAUTHORIZED | 인증 필요 |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @PostMapping("/sessions")
    public ResponseEntity<ApiResponse<ChatSessionCreateResponse>> createChatSession(
            @RequestAttribute(value = "userId", required = false)
            Long userId,

            @RequestBody(required = false)
            ChatSessionCreateRequest request
    ) {
        UUID guestSessionKey = request != null ? request.guestSessionKey() : null;

        ChatSessionCreateResponse response =
                chatSessionService.createOrGetActiveSession(userId, guestSessionKey);

        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @Operation(
            summary = "채팅 세션 상세 조회",
            description = """
                특정 채팅 세션의 정보와 대화 기록을 조회합니다.

                ### 제약사항
                - sessionId는 존재하는 채팅 세션 UUID여야 합니다.

                ### 에러 코드
                | HTTP 상태 | 에러 코드 | 설명 |
                |---|---|---|
                | 401 | AUTH_UNAUTHORIZED | 인증 필요 |
                | 404 | CHAT_SESSION_NOT_FOUND | 존재하지 않는 채팅 세션 |
                | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
                """
    )
    @GetMapping("/sessions/{sessionId}")
    public ResponseEntity<ApiResponse<ChatSessionResponse>> getChatSession(
            @Parameter(
                    description = "채팅 세션 ID(UUID)",
                    example = "3fa85f64-5717-4562-b3fc-2c963f66afa6"
            )
            @PathVariable UUID sessionId
    ) {
        ChatSessionResponse response = chatSessionService.getSession(sessionId);
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @Operation(summary = "메시지 전송(추천 요청)", description = """
            채팅 세션에 메시지를 전송하여 빵집 추천을 요청합니다.

            ### 제약사항
            - sessionId는 존재하는 채팅 세션 ID여야 합니다.
            - message는 최대 1000자입니다.

            ### 동작 정책
            - 현재 질문과 직전까지의 단기 요약본을 기반으로 응답을 생성할 수 있습니다.
            - 새로고침 또는 토큰 재발급 상황에서 서버는 저장된 요약 맥락을 복원해 사용할 수 있습니다.

            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 400 | CHAT_MESSAGE_TOO_LONG | 메시지 길이 초과 |
            | 401 | AUTH_UNAUTHORIZED | 인증 필요 |
            | 404 | CHAT_SESSION_NOT_FOUND | 채팅 세션 없음 |
            | 503 | AI_SERVICE_UNAVAILABLE | AI 추천 서비스 오류 |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @PostMapping("/sessions/{sessionId}/messages")
    public ResponseEntity<ApiResponse<ChatMessageSendResponse>> sendChatMessage(
            @Parameter(description = "채팅 세션 ID(UUID)", example = "3fa85f64-5717-4562-b3fc-2c963f66afa6")
            @PathVariable UUID sessionId,

            @Valid @RequestBody ChatMessageRequest request
    ) {
        ChatMessageSendResponse response = chatSessionService.sendMessage(sessionId, request.message(), request.keyword());
        return ResponseEntity.ok(ApiResponse.success(response));
    }

    @SecurityRequirement(name = "bearerAuth")
    @Operation(summary = "채팅 종료(대화 삭제)", description = """
            채팅 세션을 종료하고 대화를 삭제합니다.

            ### 제약사항
            - 인증이 필요합니다.

            ### 동작 정책
            - 세션 종료 시 단기 대화 데이터는 삭제될 수 있습니다.
            - 서비스 정책에 따라 장기 보관 데이터도 함께 정리될 수 있습니다.

            ### 에러 코드
            | HTTP 상태 | 에러 코드 | 설명 |
            |---|---|---|
            | 401 | AUTH_UNAUTHORIZED | 인증 필요 |
            | 404 | CHAT_SESSION_NOT_FOUND | 존재하지 않는 채팅 세션 |
            | 500 | COMMON_INTERNAL_SERVER_ERROR | 서버 내부 오류 |
            """)
    @DeleteMapping("/sessions/{sessionId}")
    public ResponseEntity<ApiResponse<Void>> deleteChatSession(
            @Parameter(
                    description = "채팅 세션 ID(UUID)",
                    example = "3fa85f64-5717-4562-b3fc-2c963f66afa6"
            )
            @PathVariable UUID sessionId
    ) {
        chatSessionService.endSession(sessionId);
        return ResponseEntity.ok(ApiResponse.success(null));
    }
}
