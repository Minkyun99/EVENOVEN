package com.evenoven.api.review.entity;

import com.evenoven.api.bakery.entity.Bakery;
import com.evenoven.api.review.domain.WaitingTime;
import com.evenoven.api.user.entity.User;
import jakarta.persistence.*;
import jakarta.validation.constraints.*;
import lombok.*;
import org.springframework.data.annotation.CreatedDate;
import org.springframework.data.annotation.LastModifiedDate;
import org.springframework.data.jpa.domain.support.AuditingEntityListener;

import java.time.LocalDate;
import java.time.LocalDateTime;

@Entity
@Table(name = "reviews")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor(access = AccessLevel.PRIVATE)
@Builder
@EntityListeners(AuditingEntityListener.class)
public class Review {

    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "bakery_id", nullable = false)
    private Bakery bakery;

    @ManyToOne(fetch = FetchType.LAZY)
    @JoinColumn(name = "user_id", nullable = true)
    private User user;

    @Builder.Default
    @Column(name = "is_active", nullable = false)
    private Boolean isActive = true;

    @Column(nullable = false)
    private Integer rating;

    @Column(name = "content", nullable = false, length = 500)
    private String content;

    @Column(name = "visit_date", nullable = false)
    private LocalDate visitDate;

    @Enumerated(EnumType.STRING)
    @Column(name = "waiting_time", nullable = false, length = 20)
    private WaitingTime waitingTime;

    @Column(name = "created_at", nullable = false, updatable = false)
    @CreatedDate
    private LocalDateTime createdAt;

    @LastModifiedDate
    @Column(name = "updated_at", nullable = false)
    private LocalDateTime updatedAt;

    public static Review create(
            Bakery bakery,
            User user,
            Integer rating,
            String content,
            LocalDate visitDate,
            WaitingTime waitingTime
    ) {
        return Review.builder()
                .bakery(bakery)
                .user(user)
                .rating(rating)
                .content(content)
                .visitDate(visitDate)
                .waitingTime(waitingTime)
                .build();
    }

    public void deactivate() {
        this.isActive = false;
        this.user = null;
    }

    public void update(
            @NotNull(message = "rating은 필수입니다.")
            @Min(value = 0, message = "rating은 0 이상이어야 합니다.")
            @Max(value = 5, message = "rating은 5 이하여야 합니다.")
            Integer rating,
            @NotBlank(message = "content는 필수입니다.")
            @Size(min = 1, max = 500, message = "content는 최소 1자 최대 500자입니다.")
            String content, @NotNull(message = "visitDate는 필수입니다.")
            LocalDate visitDate,
            @NotNull(message = "waitingTime은 필수입니다.")
            WaitingTime waitingTime
    ) {
        this.rating = rating;
        this.content = content;
        this.visitDate = visitDate;
        this.waitingTime = waitingTime;
    }
}