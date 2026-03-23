package com.evenoven.api.chat.client;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.annotation.JsonProperty;

@JsonIgnoreProperties(ignoreUnknown = true)
public record AiChatbotResponse(

        boolean success,

        @JsonProperty("session_id")
        String sessionId,

        @JsonProperty("user_id")
        String userId,

        String answer,

        String error
) {}
