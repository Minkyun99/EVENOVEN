package com.evenoven.api.chat.repository;

import com.evenoven.api.chat.entity.ChatMessage;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.UUID;

public interface ChatMessageRepository extends JpaRepository<ChatMessage, Long> {
    // 대화 기록 전체 (AI 서버 단기 메모리용 등)
    List<ChatMessage> findByChatSession_IdOrderByCreatedAtAsc(UUID sessionId);

    // 대화 기록 페이징 (히스토리 API용)
    Page<ChatMessage> findByChatSession_IdOrderByCreatedAtAsc(UUID sessionId, Pageable pageable);

    void deleteAllByChatSession_Id(UUID sessionId);
}
