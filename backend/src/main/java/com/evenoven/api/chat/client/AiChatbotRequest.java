package com.evenoven.api.chat.client;

import com.fasterxml.jackson.annotation.JsonProperty;

public record AiChatbotRequest(

        String message,

        @JsonProperty("user_id")
        String userId,

        @JsonProperty("session_id")
        String sessionId,

        @JsonProperty("short_memory")
        String shortMemory,

        Object keyword
) {}
