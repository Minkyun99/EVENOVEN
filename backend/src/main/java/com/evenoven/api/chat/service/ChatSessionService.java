package com.evenoven.api.chat.service;

import com.evenoven.api.chat.client.AiChatbotClient;
import com.evenoven.api.chat.client.AiChatbotResponse;
import com.evenoven.api.chat.dto.response.ChatMessageResponse;
import com.evenoven.api.chat.dto.response.ChatMessageSendResponse;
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
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.List;
import java.util.UUID;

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

                        ChatSession newSession = ChatSession.createUser(user);
                        return chatSessionRepository.save(newSession);
                    });

            return ChatSessionCreateResponse.from(activeSession);
        }

        // 2. 게스트
        if (guestSessionKey == null) {
            throw new CustomException(ErrorCode.COMMON_BAD_REQUEST);
        }

        ChatSession activeSession = chatSessionRepository
                .findFirstByGuestSessionKeyAndStatusOrderByCreatedAtDesc(guestSessionKey, ChatSessionStatus.ACTIVE)
                .orElseGet(() -> {
                    ChatSession newSession = ChatSession.createGuest(guestSessionKey);
                    return chatSessionRepository.save(newSession);
                });

        return ChatSessionCreateResponse.from(activeSession);
    }

    @Transactional
    public ChatMessageSendResponse sendMessage(UUID sessionId, String message, Object keyword) {
        ChatSession session = chatSessionRepository.findById(sessionId)
                .orElseThrow(() -> new CustomException(ErrorCode.CHAT_SESSION_NOT_FOUND));

        // 1. Redis에서 단기 메모리 조회
        String shortMemory = chatMemoryService.getShortMemory(sessionId);

        // 2. AI 서버 호출
        Long userId = session.getUser() != null ? session.getUser().getId() : null;
        AiChatbotResponse aiResponse = aiChatbotClient.chat(sessionId, userId, message, shortMemory, keyword);

        // 3. 사용자 메시지 저장
        ChatMessage userMessage = ChatMessage.user(session, message, null);
        chatMessageRepository.save(userMessage);

        // 4. AI 응답 메시지 저장
        ChatMessage assistantMessage = ChatMessage.assistant(session, aiResponse.answer());
        chatMessageRepository.save(assistantMessage);

        // 5. 세션 lastMessageAt 갱신
        session.touchLastMessageAt();

        // 6. Redis 단기 메모리 갱신
        String newMemory = "User: " + message + "\nAssistant: " + aiResponse.answer();
        chatMemoryService.saveShortMemory(sessionId, newMemory);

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

    @Transactional
    public void endSession(UUID sessionId) {
        ChatSession session = chatSessionRepository.findById(sessionId)
                .orElseThrow(() -> new CustomException(ErrorCode.CHAT_SESSION_NOT_FOUND));

        session.end();
        chatMemoryService.deleteShortMemory(sessionId);
        chatMessageRepository.deleteAllByChatSession_Id(sessionId);
    }
}
