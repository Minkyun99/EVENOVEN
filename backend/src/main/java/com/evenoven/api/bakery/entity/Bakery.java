package com.evenoven.api.bakery.entity;

import jakarta.persistence.*;
import jakarta.validation.constraints.NotNull;
import lombok.*;
import org.springframework.data.annotation.CreatedDate;
import org.springframework.data.annotation.LastModifiedDate;
import org.springframework.data.jpa.domain.support.AuditingEntityListener;

import java.time.LocalDateTime;
import java.util.UUID;

@Entity
@Table(name = "bakeries")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
@AllArgsConstructor(access = AccessLevel.PRIVATE)
@Builder
@EntityListeners(AuditingEntityListener.class)
public class Bakery {

    @Id
    @Column(name = "id", nullable = false)
    private UUID id;

    @Column(name = "name", nullable = false, length = 255)
    private String name;

    @Column(name = "category", length = 255)
    private String category;

    @Column(name = "district", length = 100)
    private String district;

    @Column(name = "road_address", nullable = false, columnDefinition = "TEXT")
    private String roadAddress;

    @Column(name = "jibun_address", nullable = false, columnDefinition = "TEXT")
    private String jibunAddress;

    @Column(name = "phone", length = 50)
    private String phone;

    @Column(name = "url", columnDefinition = "TEXT")
    private String url;

    @Column(name = "slug_en", length = 255)
    private String slugEn;

    @Column(name = "latitude", nullable = false)
    private Double latitude;

    @Column(name = "longitude", nullable = false)
    private Double longitude;

    @Builder.Default
    @Column(name = "rating", nullable = false)
    private Double rating = 0.0;

    @Column(name = "text_rate")
    private Double textRate;

    @Column(name = "float_rate")
    private Double floatRate;

    @Column(name = "user_rate")
    private Double userRate;

    @Column(name = "business_hours_raw", columnDefinition = "TEXT")
    private String businessHoursRaw;

    // 요일별 영업시간
    @Column(name = "monday", length = 100)
    private String monday;

    @Column(name = "tuesday", length = 100)
    private String tuesday;

    @Column(name = "wednesday", length = 100)
    private String wednesday;

    @Column(name = "thursday", length = 100)
    private String thursday;

    @Column(name = "friday", length = 100)
    private String friday;

    @Column(name = "saturday", length = 100)
    private String saturday;

    @Column(name = "sunday", length = 100)
    private String sunday;


    @Column(name = "raw_data", columnDefinition = "TEXT", nullable = false)
    private String rawData;

    @Column(name = "created_at", nullable = false, updatable = false)
    @CreatedDate
    private LocalDateTime createdAt;

    @LastModifiedDate
    @Column(name = "updated_at", nullable = false)
    private LocalDateTime updatedAt;

    public void updateRating(Double newRating) {
        this.rating = newRating;
    }
}