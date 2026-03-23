package com.evenoven.api.chat.dto.response;

import io.swagger.v3.oas.annotations.media.ArraySchema;
import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Builder;
import org.springframework.data.domain.Page;

import java.util.List;

@Schema(description = "채팅 히스토리 페이지 응답")
@Builder
public record ChatHistoryPageResponse(

        @ArraySchema(schema = @Schema(implementation = ChatMessageResponse.class))
        @Schema(description = "현재 페이지의 메시지 목록")
        List<ChatMessageResponse> content,

        @Schema(description = "현재 페이지 번호 (0부터 시작)", example = "0")
        int page,

        @Schema(description = "페이지당 메시지 수", example = "100")
        int size,

        @Schema(description = "전체 메시지 수", example = "42")
        long totalElements,

        @Schema(description = "전체 페이지 수", example = "1")
        int totalPages,

        @Schema(description = "다음 페이지 존재 여부", example = "false")
        boolean hasNext

) {
    public static ChatHistoryPageResponse from(Page<ChatMessageResponse> page) {
        return ChatHistoryPageResponse.builder()
                .content(page.getContent())
                .page(page.getNumber())
                .size(page.getSize())
                .totalElements(page.getTotalElements())
                .totalPages(page.getTotalPages())
                .hasNext(page.hasNext())
                .build();
    }
}
