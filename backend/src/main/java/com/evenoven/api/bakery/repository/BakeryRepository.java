package com.evenoven.api.bakery.repository;

import com.evenoven.api.bakery.entity.Bakery;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.util.List;
import java.util.UUID;

public interface BakeryRepository extends JpaRepository<Bakery, UUID> {
    // name에 keyword가 포함된 Bakery들을 대소문자 구분 없이 조회한다
    Page<Bakery> findByNameContainingIgnoreCase(String keyword, Pageable pageable);

    // 자동완성: keyword가 포함된 빵집 이름 목록 반환 (중복 제거, 이름순 정렬)
    @Query("SELECT DISTINCT b.name FROM Bakery b WHERE LOWER(b.name) LIKE LOWER(CONCAT('%', :keyword, '%')) ORDER BY b.name ASC")
    List<String> findNameSuggestions(@Param("keyword") String keyword, Pageable pageable);

    // rawData(JSON)에 keyword가 포함된 빵집 조회 (preferenceKeywords 매칭용)
    @Query("SELECT b FROM Bakery b WHERE LOWER(b.rawData) LIKE LOWER(CONCAT('%', :keyword, '%'))")
    List<Bakery> findByRawDataContainingKeyword(@Param("keyword") String keyword);
}
