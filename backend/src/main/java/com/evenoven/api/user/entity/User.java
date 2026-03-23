package com.evenoven.api.user.entity;

import com.evenoven.api.auth.entity.OAuthProvider;
import jakarta.persistence.*;
import jakarta.validation.constraints.NotNull;
import lombok.*;
import org.springframework.data.annotation.CreatedDate;
import org.springframework.data.annotation.LastModifiedDate;
import org.springframework.data.jpa.domain.support.AuditingEntityListener;

import java.time.LocalDateTime;

@Entity
@Getter
@Table(
        name = "users",
        uniqueConstraints = {
                @UniqueConstraint(
                        name = "uk_users_oauth_provider_id",
                        columnNames = {"oauth_provider", "oauth_provider_id"}  // 이 복합키로 unique 판별
                ),
                @UniqueConstraint(
                        name = "uk_users_nickname",
                        columnNames = {"nickname"}  // 이 키로 unique 판별
                )
        }
)
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor(access = AccessLevel.PRIVATE)
@Builder
@EntityListeners(AuditingEntityListener.class)
public class User {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "nickname", nullable = false, length = 20)
    private String nickname;

    @Column(name = "status", nullable = false, length = 20)
    @Enumerated(EnumType.STRING)
    @Builder.Default
    private UserStatus status = UserStatus.ACTIVE;

    @Column(name = "oauth_provider", nullable = false, length = 20)
    @Enumerated(EnumType.STRING)
    private OAuthProvider oauthProvider;

    @Column(name = "oauth_provider_id", nullable = false, length = 255)
    private String oauthProviderId;

    @Column(name = "created_at", nullable = false, updatable = false)
    @CreatedDate
    private LocalDateTime createdAt;

    @LastModifiedDate
    @Column(name = "updated_at", nullable = false)
    private LocalDateTime updatedAt;

    @Column(name = "long_memory_summary", columnDefinition = "TEXT")
    private String longMemorySummary;

    @Column(name = "preference_keywords", columnDefinition = "TEXT")
    private String preferenceKeywords;

    @Column(name = "long_memory_updated_at")
    private LocalDateTime longMemoryUpdatedAt;

    public void changeStatus(UserStatus status) {
        this.status = status;
    }

    public void updateLongMemory(String longMemorySummary, String preferenceKeywords) {
        this.longMemorySummary = longMemorySummary;
        this.preferenceKeywords = preferenceKeywords;
        this.longMemoryUpdatedAt = LocalDateTime.now();
    }
}