package com.evenoven.api.chat.client;

import com.evenoven.api.global.error.ErrorCode;
import com.evenoven.api.global.exception.CustomException;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

import java.util.UUID;

@Slf4j
@Component
@RequiredArgsConstructor
public class AiChatbotClient {

    private final RestClient restClient;

    @Value("${ai.chatbot.url}")
    private String aiChatbotUrl;

    public AiChatbotResponse chat(UUID sessionId, Long userId, String message, String shortMemory, Object keyword) {
        AiChatbotRequest request = new AiChatbotRequest(
                message,
                userId != null ? userId.toString() : null,
                sessionId.toString(),
                shortMemory,
                keyword
        );

        try {
            AiChatbotResponse response = restClient.post()
                    .uri(aiChatbotUrl + "/api/v1/ai/chatbot")
                    .contentType(MediaType.APPLICATION_JSON)
                    .body(request)
                    .retrieve()
                    .body(AiChatbotResponse.class);

            if (response == null || !response.success()) {
                throw new CustomException(ErrorCode.AI_SERVICE_UNAVAILABLE);
            }

            return response;

        } catch (CustomException e) {
            throw e;
        } catch (RestClientException e) {
            log.error("[AiChatbotClient] RestClientException: {}", e.getMessage(), e);
            throw new CustomException(ErrorCode.AI_SERVICE_UNAVAILABLE);
        } catch (Exception e) {
            log.error("[AiChatbotClient] Unexpected exception: {}", e.getMessage(), e);
            throw new CustomException(ErrorCode.AI_SERVICE_UNAVAILABLE);
        }
    }
}
