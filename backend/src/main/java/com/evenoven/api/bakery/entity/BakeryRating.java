package com.evenoven.api.bakery.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import lombok.*;

import java.util.UUID;

@Entity
@Table(name = "bakery_rating")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor
@Builder
public class BakeryRating {

    @Id
    @Column(name = "bakery_id")
    private UUID bakeryId;

    @Column(nullable = false)
    private int reviewCount;

    @Column(nullable = false)
    private double reviewSum;

    @Column(nullable = false)
    private double userRate;

    public void addReview(int rating) {
        reviewSum += rating;
        reviewCount += 1;
        userRate = Math.round((reviewSum / reviewCount) * 10) / 10.0;
    }

    public void updateReview(int oldRating, int newRating) {
        reviewSum = reviewSum - oldRating + newRating;
        userRate = Math.round((reviewSum / reviewCount) * 10) / 10.0;
    }

    public void removeReview(int rating) {
        reviewSum -= rating;
        reviewCount -= 1;

        if (reviewCount <= 0) {
            reviewCount = 0;
            reviewSum = 0;
            userRate = 0;
            return;
        }

        userRate = Math.round((reviewSum / reviewCount) * 10) / 10.0;
    }
}