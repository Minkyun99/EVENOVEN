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
import com.evenoven.api.chat.entity.ChatMessageRole;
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
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.ArrayList;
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

        boolean isGuest = session.getUser() == null;

        // 1. Redis 단기 메모리 조회
        String shortMemory = chatMemoryService.getShortMemory(sessionId);

        // 2. AI 서버 호출
        AiChatbotResponse aiResponse = aiChatbotClient.chat(sessionId, userId, message, shortMemory, keyword);

        // 3. 사용자 메시지 → Redis 저장
        chatMemoryService.saveMessage(sessionId, ChatMessageRole.USER, message, isGuest);

        // 4. AI 응답 메시지 → Redis 저장
        chatMemoryService.saveMessage(sessionId, ChatMessageRole.ASSISTANT, aiResponse.answer(), isGuest);

        // 5. 세션 lastMessageAt 갱신
        session.touchLastMessageAt();

        // 6. Redis 단기 메모리 갱신 (게스트 여부에 따른 TTL 분기)
        String newMemory = "User: " + message + "\nAssistant: " + aiResponse.answer();
        chatMemoryService.saveShortMemory(sessionId, newMemory, isGuest);

        return new ChatMessageSendResponse(
                sessionId,
                message,
                aiResponse.answer(),
                aiResponse.recommendedBakeries() != null ? aiResponse.recommendedBakeries() : List.of(),
                aiResponse.dailySchedules() != null ? aiResponse.dailySchedules() : List.of(),
                aiResponse.tripDays() != null ? aiResponse.tripDays() : 1,
                LocalDateTime.now()
        );
    }

    public ChatSessionResponse getSession(UUID sessionId) {
        ChatSession session = chatSessionRepository.findById(sessionId)
                .orElseThrow(() -> new CustomException(ErrorCode.CHAT_SESSION_NOT_FOUND));

        // RDB 메시지 (이전 soft-end에서 플러시된 메시지)
        List<ChatMessageResponse> rdbMessages = chatMessageRepository
                .findByChatSession_IdOrderByCreatedAtAsc(sessionId)
                .stream()
                .map(ChatMessageResponse::from)
                .toList();

        // Redis 메시지 (현재 세션, 아직 플러시되지 않은 메시지)
        List<ChatMessageResponse> redisMessages = chatMemoryService.getMessages(sessionId);

        List<ChatMessageResponse> allMessages = new ArrayList<>(rdbMessages);
        allMessages.addAll(redisMessages);

        return ChatSessionResponse.of(session, allMessages);
    }

    /**
     * 채팅 히스토리 페이징 조회.
     * RDB(이전 soft-end 플러시) + Redis(현재 세션) 메시지를 합쳐서 반환.
     */
    public ChatHistoryPageResponse getHistory(UUID sessionId, int page, int size) {
        chatSessionRepository.findById(sessionId)
                .orElseThrow(() -> new CustomException(ErrorCode.CHAT_SESSION_NOT_FOUND));

        // RDB 메시지 (이전 soft-end에서 플러시된 메시지)
        List<ChatMessageResponse> rdbMessages = chatMessageRepository
                .findByChatSession_IdOrderByCreatedAtAsc(sessionId)
                .stream()
                .map(ChatMessageResponse::from)
                .toList();

        // Redis 메시지 (현재 세션, 아직 플러시되지 않은 메시지)
        List<ChatMessageResponse> redisMessages = chatMemoryService.getMessages(sessionId);

        // 합산 (RDB가 항상 이전 데이터이므로 선행)
        List<ChatMessageResponse> allMessages = new ArrayList<>(rdbMessages);
        allMessages.addAll(redisMessages);

        // 인메모리 페이징
        int totalElements = allMessages.size();
        int totalPages = totalElements == 0 ? 1 : (int) Math.ceil((double) totalElements / size);
        int fromIndex = Math.min(page * size, totalElements);
        int toIndex = Math.min(fromIndex + size, totalElements);
        List<ChatMessageResponse> pageContent = allMessages.subList(fromIndex, toIndex);

        return ChatHistoryPageResponse.builder()
                .content(pageContent)
                .page(page)
                .size(size)
                .totalElements(totalElements)
                .totalPages(totalPages)
                .hasNext(page < totalPages - 1)
                .build();
    }

    /**
     * Soft-end: Redis 메시지 → RDB 플러시, 단기 메모리 → longMemorySummary 갱신, Redis 정리.
     * 세션 상태는 ACTIVE 유지.
     */
    @Transactional
    public void softEndSession(UUID sessionId, Long userId) {
        ChatSession session = chatSessionRepository.findById(sessionId)
                .orElseThrow(() -> new CustomException(ErrorCode.CHAT_SESSION_NOT_FOUND));

        // ENDED 세션 차단
        if (session.getStatus() == ChatSessionStatus.ENDED) {
            throw new CustomException(ErrorCode.CHAT_SESSION_ENDED);
        }

        // 회원 세션 소유자 검증
        if (session.getUser() != null) {
            if (userId == null || !session.getUser().getId().equals(userId)) {
                throw new CustomException(ErrorCode.CHAT_SESSION_FORBIDDEN);
            }
        }

        // 1. Redis 메시지 → RDB 플러시
        List<ChatMessageResponse> redisMessages = chatMemoryService.getMessages(sessionId);
        for (ChatMessageResponse msg : redisMessages) {
            ChatMessage entity = msg.role() == ChatMessageRole.USER
                    ? ChatMessage.user(session, msg.content(), null)
                    : ChatMessage.assistant(session, msg.content());
            chatMessageRepository.save(entity);
        }

        // 2. 단기 메모리 → longMemorySummary 갱신 (회원 세션에만)
        if (session.getUser() != null) {
            String shortMemory = chatMemoryService.getShortMemory(sessionId);
            if (shortMemory != null) {
                User user = userRepository.findById(session.getUser().getId())
                        .orElseThrow(() -> new CustomException(ErrorCode.USER_NOT_FOUND));
                user.updateLongMemory(shortMemory, user.getPreferenceKeywords());
            }
        }

        // 3. Redis 정리 (메시지 + 단기 메모리)
        chatMemoryService.deleteMessages(sessionId);
        chatMemoryService.deleteShortMemory(sessionId);

        // 4. 회원 세션 종료 시 AI 키워드 업데이트 (실패 시 1회 재시도 후 pass)
        Long sessionUserId = session.getUser() != null ? session.getUser().getId() : null;
        if (sessionUserId != null) {
            boolean success = aiChatbotClient.updateKeyword(sessionUserId);
            if (!success) {
                log.warn("[ChatSessionService] softEnd updateKeyword 1차 실패, 재시도 userId={}", sessionUserId);
                boolean retry = aiChatbotClient.updateKeyword(sessionUserId);
                if (!retry) {
                    log.warn("[ChatSessionService] softEnd updateKeyword 2차 실패, pass userId={}", sessionUserId);
                }
            }
        }

        // 세션 상태는 ACTIVE 유지
        log.info("[ChatSessionService] softEnd sessionId={}", sessionId);
    }

    /**
     * Hard-end: Redis 메시지 삭제, RDB 메시지 삭제, longMemorySummary 갱신, 세션 종료.
     */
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

        // 1. 단기 메모리 → longMemorySummary 갱신 (회원 세션에만, Redis 삭제 전에)
        if (sessionUserId != null) {
            String shortMemory = chatMemoryService.getShortMemory(sessionId);
            if (shortMemory != null) {
                User user = userRepository.findById(sessionUserId)
                        .orElseThrow(() -> new CustomException(ErrorCode.USER_NOT_FOUND));
                user.updateLongMemory(shortMemory, user.getPreferenceKeywords());
            }
        }

        // 2. Redis 정리 (메시지 + 단기 메모리)
        chatMemoryService.deleteMessages(sessionId);
        chatMemoryService.deleteShortMemory(sessionId);

        // 3. RDB 메시지 삭제
        chatMessageRepository.deleteAllByChatSession_Id(sessionId);

        // 4. 세션 종료
        session.end();

        // 5. 회원 세션 종료 시 AI 키워드 업데이트 (실패 시 1회 재시도 후 pass)
        if (sessionUserId != null) {
            boolean success = aiChatbotClient.updateKeyword(sessionUserId);
            if (!success) {
                log.warn("[ChatSessionService] updateKeyword 1차 실패, 재시도 userId={}", sessionUserId);
                boolean retry = aiChatbotClient.updateKeyword(sessionUserId);
                if (!retry) {
                    log.warn("[ChatSessionService] updateKeyword 2차 실패, pass userId={}", sessionUserId);
                }
            }
        }
    }

    /**
     * keyword-update 프록시: 프론트엔드가 원하는 타이밍에 호출.
     */
    public void updateKeyword(Long userId) {
        if (userId == null) {
            throw new CustomException(ErrorCode.AUTH_UNAUTHORIZED);
        }

        boolean success = aiChatbotClient.updateKeyword(userId);
        if (!success) {
            log.warn("[ChatSessionService] keyword-update 1차 실패, 재시도 userId={}", userId);
            boolean retry = aiChatbotClient.updateKeyword(userId);
            if (!retry) {
                log.warn("[ChatSessionService] keyword-update 2차 실패, pass userId={}", userId);
            }
        }
    }

    /**
     * 게스트 채팅 세션을 로그인한 회원에게 귀속.
     *
     * - 회원에게 기존 활성 세션이 있으면 → 게스트 메시지를 기존 세션 Redis에 병합 후 게스트 세션 종료
     * - 기존 세션이 없으면 → 게스트 세션을 그대로 회원 세션으로 전환
     */
    @Transactional
    public ChatSessionClaimResponse claimGuestSession(Long userId, UUID guestSessionKey) {
        // 1. 게스트 세션 조회
        ChatSession guestSession = chatSessionRepository
                .findFirstByGuestSessionKeyOrderByCreatedAtDesc(guestSessionKey)
                .orElseThrow(() -> new CustomException(ErrorCode.CHAT_GUEST_SESSION_NOT_FOUND));

        // 이미 귀속 또는 병합된 세션인지 확인
        if (guestSession.getUser() != null || guestSession.getStatus() == ChatSessionStatus.ENDED) {
            throw new CustomException(ErrorCode.CHAT_SESSION_ALREADY_CLAIMED);
        }

        User user = userRepository.findById(userId)
                .orElseThrow(() -> new CustomException(ErrorCode.USER_NOT_FOUND));

        // 2. 회원의 기존 활성 세션 조회
        Optional<ChatSession> existingSessionOpt = chatSessionRepository
                .findFirstByUser_IdAndStatusOrderByCreatedAtDesc(userId, ChatSessionStatus.ACTIVE);

        if (existingSessionOpt.isPresent()) {
            // 3-A. 기존 세션 있음 → 게스트 메시지를 기존 세션 Redis에 병합
            ChatSession existingSession = existingSessionOpt.get();

            List<ChatMessageResponse> guestMessages = chatMemoryService.getMessages(guestSession.getId());
            for (ChatMessageResponse msg : guestMessages) {
                chatMemoryService.saveMessage(existingSession.getId(), msg.role(), msg.content(), false);
            }

            // 기존 세션 Redis 단기 메모리 갱신 (게스트 메모리 인계)
            String guestMemory = chatMemoryService.getShortMemory(guestSession.getId());
            if (guestMemory != null) {
                chatMemoryService.saveShortMemory(existingSession.getId(), guestMemory, false);
            }

            // 기존 세션 lastMessageAt 갱신
            if (!guestMessages.isEmpty()) {
                existingSession.touchLastMessageAt();
            }

            // 게스트 세션 Redis 정리 및 종료
            chatMemoryService.deleteMessages(guestSession.getId());
            chatMemoryService.deleteShortMemory(guestSession.getId());
            guestSession.end();

            return ChatSessionClaimResponse.of(existingSession, true);
        }

        // 3-B. 기존 세션 없음 → 게스트 세션을 회원 세션으로 전환
        guestSession.claim(user);

        // 게스트 Redis 메시지 TTL을 회원 TTL(48h)로 갱신
        chatMemoryService.refreshMessagesTtl(guestSession.getId(), false);

        // 게스트 Redis 단기 메모리 TTL을 회원 TTL(48h)로 갱신
        String guestMemory = chatMemoryService.getShortMemory(guestSession.getId());
        if (guestMemory != null) {
            chatMemoryService.saveShortMemory(guestSession.getId(), guestMemory, false);
        }

        return ChatSessionClaimResponse.of(guestSession, false);
    }
}
