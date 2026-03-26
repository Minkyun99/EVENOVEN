package com.evenoven.api.route.repository;

import com.evenoven.api.route.entity.Route;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;

public interface RouteRepository extends JpaRepository<Route, Long> {
    Page<Route> findByOwnerUser_Id(Long userId, Pageable pageable);
    List<Route> findAllByOwnerUser_Id(Long userId);
}
