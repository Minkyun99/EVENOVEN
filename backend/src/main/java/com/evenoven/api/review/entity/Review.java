package com.evenoven.api.review.entity;

import com.evenoven.api.bakery.entity.Bakery;
import com.evenoven.api.review.domain.WaitingTime;
import com.evenoven.api.user.entity.User;
import jakarta.persistence.*;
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
    @JoinColumn(name = "user_id", nullable = false)
    private User user;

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
}