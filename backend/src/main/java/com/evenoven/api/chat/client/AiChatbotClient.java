package com.evenoven.api.chat.client;

import com.evenoven.api.global.error.ErrorCode;
import com.evenoven.api.global.exception.CustomException;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

@Slf4j
@Component
@RequiredArgsConstructor
public class AiChatbotClient {

    private final ObjectMapper objectMapper;

    @Value("${ai.chatbot.url}")
    private String aiChatbotUrl;

    @Value("${ai.keyword.url}")
    private String aiKeywordUrl;

    public boolean updateKeyword(Long userId) {
        Map<String, Object> requestMap = new LinkedHashMap<>();
        requestMap.put("userId", userId);

        try {
            String requestBody = objectMapper.writeValueAsString(requestMap);
            log.info("[AiChatbotClient] updateKeyword userId={}", userId);

            HttpClient httpClient = HttpClient.newBuilder()
                    .version(java.net.http.HttpClient.Version.HTTP_1_1)
                    .connectTimeout(Duration.ofSeconds(10))
                    .build();
            HttpRequest request = HttpRequest.newBuilder()
                    .uri(URI.create(aiKeywordUrl + "/api/v1/ai/keyword_update"))
                    .header("Content-Type", "application/json")
                    .timeout(Duration.ofSeconds(30))
                    .POST(HttpRequest.BodyPublishers.ofString(requestBody, java.nio.charset.StandardCharsets.UTF_8))
                    .build();

            HttpResponse<String> httpResponse = httpClient.send(request, HttpResponse.BodyHandlers.ofString());
            log.info("[AiChatbotClient] updateKeyword response status={}, body={}", httpResponse.statusCode(), httpResponse.body());

            return httpResponse.statusCode() == 200;

        } catch (Exception e) {
            log.warn("[AiChatbotClient] updateKeyword failed: {} ({})", e.getMessage(), e.getClass().getSimpleName());
            return false;
        }
    }

    public AiChatbotResponse chat(UUID sessionId, Long userId, String message, String shortMemory, Object keyword) {
        Map<String, Object> requestMap = new LinkedHashMap<>();
        requestMap.put("message", message);
        requestMap.put("user_id", userId != null ? userId.toString() : null);
        requestMap.put("session_id", sessionId.toString());
        requestMap.put("short_memory", shortMemory != null ? shortMemory : "");
        requestMap.put("keyword", keyword);

        try {
            String requestBody = objectMapper.writeValueAsString(requestMap);
            log.info("[AiChatbotClient] Sending to {}: {}", aiChatbotUrl, requestBody);

            HttpClient httpClient = HttpClient.newBuilder()
                    .version(java.net.http.HttpClient.Version.HTTP_1_1)
                    .connectTimeout(Duration.ofSeconds(10))
                    .build();
            HttpRequest request = HttpRequest.newBuilder()
                    .uri(URI.create(aiChatbotUrl + "/api/v1/ai/chatbot"))
                    .header("Content-Type", "application/json")
                    .timeout(Duration.ofSeconds(60))
                    .POST(HttpRequest.BodyPublishers.ofString(requestBody, java.nio.charset.StandardCharsets.UTF_8))
                    .build();

            HttpResponse<String> httpResponse = httpClient.send(request, HttpResponse.BodyHandlers.ofString());
            log.info("[AiChatbotClient] Response status: {}, body: {}", httpResponse.statusCode(), httpResponse.body().substring(0, Math.min(200, httpResponse.body().length())));

            if (httpResponse.statusCode() != 200) {
                log.error("[AiChatbotClient] AI server returned {}: {}", httpResponse.statusCode(), httpResponse.body());
                throw new CustomException(ErrorCode.AI_SERVICE_UNAVAILABLE);
            }

            AiChatbotResponse response = objectMapper.readValue(httpResponse.body(), AiChatbotResponse.class);

            if (response == null || !response.success()) {
                throw new CustomException(ErrorCode.AI_SERVICE_UNAVAILABLE);
            }

            return response;

        } catch (CustomException e) {
            throw e;
        } catch (Exception e) {
            log.error("[AiChatbotClient] Exception: {} ({})", e.getMessage(), e.getClass().getSimpleName(), e);
            throw new CustomException(ErrorCode.AI_SERVICE_UNAVAILABLE);
        }
    }
}
