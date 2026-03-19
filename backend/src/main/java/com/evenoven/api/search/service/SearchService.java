package com.evenoven.api.search.service;

import com.evenoven.api.bakery.dto.response.BakerySummaryPageResponse;
import com.evenoven.api.bakery.dto.response.BakerySummaryResponse;
import com.evenoven.api.bakery.entity.Bakery;
import com.evenoven.api.bakery.repository.BakeryRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.stereotype.Service;

@Service
@RequiredArgsConstructor
public class SearchService {
    private final BakeryRepository bakeryRepository;

    public BakerySummaryPageResponse searchBakeries(String keyword, int page, int size) {
        Pageable pageable = PageRequest.of(page, size);

        Page<Bakery> bakeryPage =
                bakeryRepository.findByNameContainingIgnoreCase(keyword, pageable);

        return BakerySummaryPageResponse.from(
                bakeryPage.map(BakerySummaryResponse::from)
        );
    }
}
