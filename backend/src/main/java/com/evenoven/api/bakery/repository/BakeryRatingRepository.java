package com.evenoven.api.bakery.repository;

import com.evenoven.api.bakery.entity.BakeryRating;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.UUID;

public interface BakeryRatingRepository extends JpaRepository<BakeryRating, UUID> {
}
