package com.evenoven.api.chat.service;

import com.evenoven.api.chat.client.AiChatbotClient;
import com.evenoven.api.chat.client.AiChatbotResponse;
import com.evenoven.api.chat.dto.response.ChatMessageResponse;
import com.evenoven.api.chat.dto.response.ChatMessageSendResponse;
import com.evenoven.api.chat.dto.response.ChatHistoryPageResponse;
import com.evenoven.api.chat.dto.response.ChatSessionClaimResponse;
import com.evenoven.api.chat.dto.response.ChatSessionCreateResponse;
import com.evenoven.api.chat.dto.response.ChatSessionResponse;
import com.evenoven.api.chat.entity.ChatMessage;
import com.evenoven.api.chat.entity.ChatSession;
import com.evenoven.api.chat.entity.ChatSessionStatus;
import com.evenoven.api.chat.repository.ChatMessageRepository;
import com.evenoven.api.chat.repository.ChatSessionRepository;
import com.evenoven.api.global.error.ErrorCode;
import com.evenoven.api.global.exception.CustomException;
import com.evenoven.api.user.entity.User;
import com.evenoven.api.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

@Slf4j
@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class ChatSessionService {

    private final ChatSessionRepository chatSessionRepository;
    private final ChatMessageRepository chatMessageRepository;
    private final UserRepository userRepository;
    private final ChatMemoryService chatMemoryService;
    private final AiChatbotClient aiChatbotClient;

    @Transactional
    public ChatSessionCreateResponse createOrGetActiveSession(Long userId, UUID guestSessionKey) {

        // 1. 회원
        if (userId != null) {
            ChatSession activeSession = chatSessionRepository
                    .findFirstByUser_IdAndStatusOrderByCreatedAtDesc(userId, ChatSessionStatus.ACTIVE)
                    .orElseGet(() -> {
                        User user = userRepository.findById(userId)
                                .orElseThrow(() -> new CustomException(ErrorCode.USER_NOT_FOUND));
                        return chatSessionRepository.save(ChatSession.createUser(user));
                    });

            return ChatSessionCreateResponse.from(activeSession);
        }

        // 2. 게스트
        if (guestSessionKey == null) {
            throw new CustomException(ErrorCode.COMMON_BAD_REQUEST);
        }

        ChatSession activeSession = chatSessionRepository
                .findFirstByGuestSessionKeyAndStatusOrderByCreatedAtDesc(guestSessionKey, ChatSessionStatus.ACTIVE)
                .orElseGet(() -> chatSessionRepository.save(ChatSession.createGuest(guestSessionKey)));

        return ChatSessionCreateResponse.from(activeSession);
    }

    @Transactional
    public ChatMessageSendResponse sendMessage(UUID sessionId, Long userId, String message, Object keyword) {
        ChatSession session = chatSessionRepository.findById(sessionId)
                .orElseThrow(() -> new CustomException(ErrorCode.CHAT_SESSION_NOT_FOUND));

        // ENDED 세션 차단
        if (session.getStatus() == ChatSessionStatus.ENDED) {
            throw new CustomException(ErrorCode.CHAT_SESSION_ENDED);
        }

        // 회원 세션 소유자 검증 (게스트 세션은 sessionId 자체가 접근 키)
        if (session.getUser() != null) {
            if (userId == null || !session.getUser().getId().equals(userId)) {
                throw new CustomException(ErrorCode.CHAT_SESSION_FORBIDDEN);
            }
        }

        // 1. Redis 단기 메모리 조회
        String shortMemory = chatMemoryService.getShortMemory(sessionId);

        // 2. AI 서버 호출
        AiChatbotResponse aiResponse = aiChatbotClient.chat(sessionId, userId, message, shortMemory, keyword);

        // 3. 사용자 메시지 저장
        chatMessageRepository.save(ChatMessage.user(session, message, null));

        // 4. AI 응답 메시지 저장
        chatMessageRepository.save(ChatMessage.assistant(session, aiResponse.answer()));

        // 5. 세션 lastMessageAt 갱신
        session.touchLastMessageAt();

        // 6. Redis 단기 메모리 갱신 (게스트 여부에 따른 TTL 분기)
        boolean isGuest = session.getUser() == null;
        String newMemory = "User: " + message + "\nAssistant: " + aiResponse.answer();
        chatMemoryService.saveShortMemory(sessionId, newMemory, isGuest);

        return new ChatMessageSendResponse(
                sessionId,
                message,
                aiResponse.answer(),
                List.of(),
                LocalDateTime.now()
        );
    }

    public ChatSessionResponse getSession(UUID sessionId) {
        ChatSession session = chatSessionRepository.findById(sessionId)
                .orElseThrow(() -> new CustomException(ErrorCode.CHAT_SESSION_NOT_FOUND));

        List<ChatMessageResponse> messages = chatMessageRepository
                .findByChatSession_IdOrderByCreatedAtAsc(sessionId)
                .stream()
                .map(ChatMessageResponse::from)
                .toList();

        return ChatSessionResponse.of(session, messages);
    }

    /**
     * 채팅 히스토리 페이징 조회.
     * sessionId를 알고 있으면 게스트/회원 구분 없이 조회 가능.
     * (UUID는 추측 불가능 → sessionId 자체가 접근 키 역할)
     */
    public ChatHistoryPageResponse getHistory(UUID sessionId, int page, int size) {
        chatSessionRepository.findById(sessionId)
                .orElseThrow(() -> new CustomException(ErrorCode.CHAT_SESSION_NOT_FOUND));

        Pageable pageable = PageRequest.of(page, size);
        Page<ChatMessage> messagePage = chatMessageRepository
                .findByChatSession_IdOrderByCreatedAtAsc(sessionId, pageable);

        Page<ChatMessageResponse> responsePage = messagePage.map(ChatMessageResponse::from);
        return ChatHistoryPageResponse.from(responsePage);
    }

    /**
     * 게스트 채팅 세션을 로그인한 회원에게 귀속.
     *
     * - 회원에게 기존 활성 세션이 있으면 → 게스트 메시지를 기존 세션에 병합 후 게스트 세션 종료
     * - 기존 세션이 없으면 → 게스트 세션을 그대로 회원 세션으로 전환
     */
    @Transactional
    public ChatSessionClaimResponse claimGuestSession(Long userId, UUID guestSessionKey) {
        // 1. 게스트 세션 조회 (상태 무관: ACTIVE 게스트 세션)
        ChatSession guestSession = chatSessionRepository
                .findFirstByGuestSessionKeyOrderByCreatedAtDesc(guestSessionKey)
                .orElseThrow(() -> new CustomException(ErrorCode.CHAT_GUEST_SESSION_NOT_FOUND));

        // 이미 귀속 또는 병합된 세션인지 확인 (claim → user 설정됨, merge → ENDED 처리됨)
        if (guestSession.getUser() != null || guestSession.getStatus() == ChatSessionStatus.ENDED) {
            throw new CustomException(ErrorCode.CHAT_SESSION_ALREADY_CLAIMED);
        }

        User user = userRepository.findById(userId)
                .orElseThrow(() -> new CustomException(ErrorCode.USER_NOT_FOUND));

        // 2. 회원의 기존 활성 세션 조회
        Optional<ChatSession> existingSessionOpt = chatSessionRepository
                .findFirstByUser_IdAndStatusOrderByCreatedAtDesc(userId, ChatSessionStatus.ACTIVE);

        if (existingSessionOpt.isPresent()) {
            // 3-A. 기존 세션 있음 → 게스트 메시지 병합
            ChatSession existingSession = existingSessionOpt.get();

            List<ChatMessage> guestMessages = chatMessageRepository
                    .findByChatSession_IdOrderByCreatedAtAsc(guestSession.getId());

            for (ChatMessage guestMsg : guestMessages) {
                ChatMessage merged = guestMsg.getRole() == com.evenoven.api.chat.entity.ChatMessageRole.USER
                        ? ChatMessage.user(existingSession, guestMsg.getContent(), guestMsg.getKeywords())
                        : ChatMessage.assistant(existingSession, guestMsg.getContent());
                chatMessageRepository.save(merged);
            }

            // 기존 세션 lastMessageAt 갱신
            if (!guestMessages.isEmpty()) {
                existingSession.touchLastMessageAt();
            }

            // 기존 세션 Redis 메모리 갱신 (삭제 전에 먼저 읽어야 함)
            String guestMemory = chatMemoryService.getShortMemory(guestSession.getId());
            if (guestMemory != null) {
                chatMemoryService.saveShortMemory(existingSession.getId(), guestMemory, false);
            }

            // 게스트 세션 종료 및 Redis 삭제
            guestSession.end();
            chatMemoryService.deleteShortMemory(guestSession.getId());

            return ChatSessionClaimResponse.of(existingSession, true);
        }

        // 3-B. 기존 세션 없음 → 게스트 세션을 회원 세션으로 전환
        guestSession.claim(user);

        // 게스트 Redis 메모리를 회원 TTL(48h)로 갱신
        String guestMemory = chatMemoryService.getShortMemory(guestSession.getId());
        if (guestMemory != null) {
            chatMemoryService.saveShortMemory(guestSession.getId(), guestMemory, false);
        }

        return ChatSessionClaimResponse.of(guestSession, false);
    }

    @Transactional
    public void endSession(UUID sessionId, Long userId) {
        ChatSession session = chatSessionRepository.findById(sessionId)
                .orElseThrow(() -> new CustomException(ErrorCode.CHAT_SESSION_NOT_FOUND));

        // 회원 세션 소유자 검증 (게스트 세션은 sessionId 자체가 접근 키)
        if (session.getUser() != null) {
            if (userId == null || !session.getUser().getId().equals(userId)) {
                throw new CustomException(ErrorCode.CHAT_SESSION_FORBIDDEN);
            }
        }

        Long sessionUserId = session.getUser() != null ? session.getUser().getId() : null;

        session.end();
        chatMemoryService.deleteShortMemory(sessionId);
        chatMessageRepository.deleteAllByChatSession_Id(sessionId);

        // 회원 세션 종료 시 AI 장기기억 업데이트 (실패 시 1회 재시도 후 pass)
        if (sessionUserId != null) {
            boolean success = aiChatbotClient.uploadVectorDb(sessionUserId);
            if (!success) {
                log.warn("[ChatSessionService] uploadVectorDb 1차 실패, 재시도 userId={}", sessionUserId);
                boolean retry = aiChatbotClient.uploadVectorDb(sessionUserId);
                if (!retry) {
                    log.warn("[ChatSessionService] uploadVectorDb 2차 실패, pass userId={}", sessionUserId);
                }
            }
        }
    }
}
