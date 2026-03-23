package com.evenoven.api.chat.service;

import lombok.RequiredArgsConstructor;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class ChatMemoryService {

    // 게스트: 6시간 (로그인 유도, 어차피 claim 후 삭제)
    private static final Duration GUEST_TTL = Duration.ofHours(6);
    // 회원: 48시간 (며칠 후 돌아와도 맥락 유지)
    private static final Duration USER_TTL = Duration.ofHours(48);

    private final StringRedisTemplate stringRedisTemplate;

    private String key(UUID sessionId) {
        return "chat:short-memory:" + sessionId;
    }

    public String getShortMemory(UUID sessionId) {
        return stringRedisTemplate.opsForValue().get(key(sessionId));
    }

    public void saveShortMemory(UUID sessionId, String shortMemory, boolean isGuest) {
        Duration ttl = isGuest ? GUEST_TTL : USER_TTL;
        stringRedisTemplate.opsForValue().set(key(sessionId), shortMemory, ttl);
    }

    public void deleteShortMemory(UUID sessionId) {
        stringRedisTemplate.delete(key(sessionId));
    }
}
