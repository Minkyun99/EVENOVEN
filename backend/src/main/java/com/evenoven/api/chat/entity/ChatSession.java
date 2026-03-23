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

        // 게스트용 임시 식별 키
        @Column(name = "guest_session_key")
        private UUID guestSessionKey;

        @Enumerated(EnumType.STRING)
        @Column(name = "status", nullable = false, length = 20)
        @Builder.Default
        private ChatSessionStatus status = ChatSessionStatus.ACTIVE;

        // 단기 요약 저장
        @Column(name = "summary")
        private String summary;

        @Column(name = "claimed_at")
        private LocalDateTime claimedAt;

        @Column(name = "last_message_at")
        private LocalDateTime lastMessageAt;

        @Column(name = "created_at", nullable = false, updatable = false)
        @CreatedDate
        private LocalDateTime createdAt;

        // ===== 생성 =====
        public static ChatSession createGuest(UUID guestSessionKey) {
            return ChatSession.builder()
                    .guestSessionKey(guestSessionKey)
                    .build();
        }

        public static ChatSession createUser(User user) {
            return ChatSession.builder()
                    .user(user)
                    .build();
        }

        // ===== 상태 변경 =====
        public void claim(User user) {
            this.user = user;
            this.claimedAt = LocalDateTime.now();
            this.guestSessionKey = null;
        }

        public void touchLastMessageAt() {
            this.lastMessageAt = LocalDateTime.now();
        }

        public void end() {
            this.status = ChatSessionStatus.ENDED;
        }
}
