package com.evenoven.api.route.repository;

import com.evenoven.api.route.entity.RouteBakery;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface RouteBakeryRepository extends JpaRepository<RouteBakery, Long> {

    List<RouteBakery> findByRoute_IdOrderBySequenceAsc(Long routeId);

    void deleteAllByRoute_Id(Long routeId);
}
