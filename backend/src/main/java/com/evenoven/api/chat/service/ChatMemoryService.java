package com.evenoven.api.chat.service;

import com.evenoven.api.chat.dto.response.ChatMessageResponse;
import com.evenoven.api.chat.entity.ChatMessageRole;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Objects;
import java.util.UUID;

@Slf4j
@Service
@RequiredArgsConstructor
public class ChatMemoryService {

    // 게스트: 6시간 (로그인 유도, 어차피 claim 후 삭제)
    private static final Duration GUEST_TTL = Duration.ofHours(6);
    // 회원: 48시간 (며칠 후 돌아와도 맥락 유지)
    private static final Duration USER_TTL = Duration.ofHours(48);

    private final StringRedisTemplate stringRedisTemplate;
    private final ObjectMapper objectMapper;

    // ─── Short Memory (단기 대화 요약) ───────────────────────────────────────

    private String shortMemoryKey(UUID sessionId) {
        return "chat:short-memory:" + sessionId;
    }

    public String getShortMemory(UUID sessionId) {
        return stringRedisTemplate.opsForValue().get(shortMemoryKey(sessionId));
    }

    public void saveShortMemory(UUID sessionId, String shortMemory, boolean isGuest) {
        Duration ttl = isGuest ? GUEST_TTL : USER_TTL;
        stringRedisTemplate.opsForValue().set(shortMemoryKey(sessionId), shortMemory, ttl);
    }

    public void deleteShortMemory(UUID sessionId) {
        stringRedisTemplate.delete(shortMemoryKey(sessionId));
    }

    // ─── Message List (세션 메시지 임시 저장) ────────────────────────────────

    private String messagesKey(UUID sessionId) {
        return "chat:messages:" + sessionId;
    }

    /**
     * 메시지를 Redis List에 추가 (rightPush = 오래된 것부터 순서 보장).
     */
    public void saveMessage(UUID sessionId, ChatMessageRole role, String content, boolean isGuest) {
        try {
            String json = objectMapper.writeValueAsString(
                    new RedisMessageEntry(role.name(), content, LocalDateTime.now().toString())
            );
            stringRedisTemplate.opsForList().rightPush(messagesKey(sessionId), json);
            Duration ttl = isGuest ? GUEST_TTL : USER_TTL;
            stringRedisTemplate.expire(messagesKey(sessionId), ttl);
        } catch (JsonProcessingException e) {
            log.warn("[ChatMemoryService] saveMessage serialize failed: {}", e.getMessage());
        }
    }

    /**
     * Redis에 저장된 메시지 목록을 삽입 순서대로 반환.
     */
    public List<ChatMessageResponse> getMessages(UUID sessionId) {
        List<String> jsons = stringRedisTemplate.opsForList().range(messagesKey(sessionId), 0, -1);
        if (jsons == null) return List.of();

        return jsons.stream()
                .map(json -> {
                    try {
                        RedisMessageEntry entry = objectMapper.readValue(json, RedisMessageEntry.class);
                        return ChatMessageResponse.builder()
                                .role(ChatMessageRole.valueOf(entry.role()))
                                .content(entry.content())
                                .createdAt(LocalDateTime.parse(entry.createdAt()))
                                .build();
                    } catch (Exception e) {
                        log.warn("[ChatMemoryService] getMessages deserialize failed: {}", e.getMessage());
                        return null;
                    }
                })
                .filter(Objects::nonNull)
                .toList();
    }

    /**
     * Redis 메시지 목록 전체 삭제.
     */
    public void deleteMessages(UUID sessionId) {
        stringRedisTemplate.delete(messagesKey(sessionId));
    }

    /**
     * Redis 메시지 목록 TTL을 회원 TTL(48h)로 갱신 (게스트 → 회원 전환 시).
     */
    public void refreshMessagesTtl(UUID sessionId, boolean isGuest) {
        Duration ttl = isGuest ? GUEST_TTL : USER_TTL;
        stringRedisTemplate.expire(messagesKey(sessionId), ttl);
    }

    // ─── Internal DTO ────────────────────────────────────────────────────────

    private record RedisMessageEntry(String role, String content, String createdAt) {}
}
