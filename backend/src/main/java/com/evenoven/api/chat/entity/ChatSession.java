package com.evenoven.api.chat.entity;

import com.evenoven.api.user.entity.User;
import jakarta.persistence.*;
import lombok.*;
import org.springframework.data.annotation.CreatedDate;
import org.springframework.data.jpa.domain.support.AuditingEntityListener;

import java.time.LocalDateTime;
import java.util.UUID;

    @Entity
    @Table(name = "chat_sessions")
    @Getter
    @NoArgsConstructor(access = AccessLevel.PROTECTED)
    @AllArgsConstructor(access = AccessLevel.PRIVATE)
    @Builder
    @EntityListeners(AuditingEntityListener.class)
    public class ChatSession {

        @Id
        @GeneratedValue(strategy = GenerationType.UUID)
        private UUID id;

        // 회원이면 값 있음, 게스트면 null
        @ManyToOne(fetch = FetchType.LAZY)
        @JoinColumn(name = "user_id")
        private User user;

        // 게스트용 임시 식별 키 -> 이건 redis에 uuid로 관리 안해도 되는건가?
        @Column(name = "guest_session_key", length = 100)
        private String guestSessionKey;

        @Enumerated(EnumType.STRING)
        @Column(name = "status", nullable = false, length = 20)
        @Builder.Default
        private ChatSessionStatus status = ChatSessionStatus.ACTIVE;

        // 단기 요약 저장
        private String summary;

        private LocalDateTime claimedAt;

        private LocalDateTime lastMessageAt;

        @Column(name = "created_at", nullable = false, updatable = false)
        @CreatedDate
        private LocalDateTime createdAt;

        public static ChatSession create(User user) {
            return ChatSession.builder()
                    .user(user)
                    .build();
        }
}
