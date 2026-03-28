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
    // 이름/지역/메뉴키워드 통합 검색: 이름 시작 일치 → 이름 포함 → rawData(메뉴) 포함 순 우선
    @Query("""
            SELECT b FROM Bakery b
            WHERE LOWER(b.name) LIKE LOWER(CONCAT('%', :keyword, '%'))
               OR LOWER(b.district) LIKE LOWER(CONCAT('%', :keyword, '%'))
               OR LOWER(b.rawData) LIKE LOWER(CONCAT('%', :keyword, '%'))
            ORDER BY
              CASE WHEN LOWER(b.name) LIKE LOWER(CONCAT(:keyword, '%')) THEN 0
                   WHEN LOWER(b.name) LIKE LOWER(CONCAT('%', :keyword, '%')) THEN 1
                   WHEN LOWER(b.district) LIKE LOWER(CONCAT('%', :keyword, '%')) THEN 2
                   ELSE 3 END ASC,
              b.name ASC
            """)
    Page<Bakery> findByKeywordOrderByRelevance(@Param("keyword") String keyword, Pageable pageable);

    // 자동완성: keyword가 포함된 빵집 이름 목록 반환 (시작 일치 우선, 이름순 정렬)
    // PostgreSQL은 SELECT DISTINCT 시 ORDER BY 절에 SELECT 목록에 없는 표현식 사용 불가 → 서브쿼리로 우선순위 컬럼 포함 후 외부 정렬
    @Query(value = """
            SELECT name FROM (
                SELECT DISTINCT b.name,
                    CASE WHEN LOWER(b.name) LIKE LOWER(CONCAT(:keyword, '%')) THEN 0 ELSE 1 END AS priority
                FROM bakeries b
                WHERE LOWER(b.name) LIKE LOWER(CONCAT('%', :keyword, '%'))
            ) sub
            ORDER BY priority ASC, name ASC
            """, nativeQuery = true)
    List<String> findNameSuggestions(@Param("keyword") String keyword, Pageable pageable);

    // name/category/district/rawData에 keyword가 포함된 빵집 조회 (preferenceKeywords 매칭용)
    @Query("""
            SELECT b FROM Bakery b
            WHERE LOWER(b.name) LIKE LOWER(CONCAT('%', :keyword, '%'))
               OR LOWER(b.category) LIKE LOWER(CONCAT('%', :keyword, '%'))
               OR LOWER(b.district) LIKE LOWER(CONCAT('%', :keyword, '%'))
               OR LOWER(b.rawData) LIKE LOWER(CONCAT('%', :keyword, '%'))
            """)
    List<Bakery> findByRawDataContainingKeyword(@Param("keyword") String keyword);
}
