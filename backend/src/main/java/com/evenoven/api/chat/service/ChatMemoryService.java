package com.evenoven.api.chat.service;

import lombok.RequiredArgsConstructor;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.util.UUID;

@Service
@RequiredArgsConstructor
public class ChatMemoryService {

    private final StringRedisTemplate stringRedisTemplate;

    private String key(UUID sessionId) {
        return "chat:short-memory:" + sessionId;
    }

    public String getShortMemory(UUID sessionId) {
        return stringRedisTemplate.opsForValue().get(key(sessionId));
    }

    public void saveShortMemory(UUID sessionId, String shortMemory) {
        stringRedisTemplate.opsForValue()
                .set(key(sessionId), shortMemory, Duration.ofHours(24));
    }

    public void deleteShortMemory(UUID sessionId) {
        stringRedisTemplate.delete(key(sessionId));
    }
}
