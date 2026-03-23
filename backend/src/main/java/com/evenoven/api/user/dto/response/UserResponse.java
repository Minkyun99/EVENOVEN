package com.evenoven.api.user.dto.response;

import io.swagger.v3.oas.annotations.media.Schema;

import java.time.LocalDateTime;

@Schema(description = "유저 정보 응답")
public record UserResponse(

        @Schema(description = "유저 ID", example = "12")
        Long userId,

        @Schema(description = "닉네임", example = "바삭한에그타르트")
        String nickname,

        @Schema(description = "생성(가입) 시간", example = "2026-03-23T10:00:00")
        LocalDateTime createdAt,

        @Schema(description = "수정 시간", example = "2026-03-23T10:20:00")
        LocalDateTime updatedAt

) {}