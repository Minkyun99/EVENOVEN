package com.evenoven.api.bakery.repository;

import com.evenoven.api.bakery.entity.Bakery;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

import java.util.UUID;

public interface BakeryRepository extends JpaRepository<Bakery, UUID> {
    // name에 keyword가 포함된 Bakery들을 대소문자 구분 없이 조회한다
    Page<Bakery> findByNameContainingIgnoreCase(String keyword, Pageable pageable);
}
