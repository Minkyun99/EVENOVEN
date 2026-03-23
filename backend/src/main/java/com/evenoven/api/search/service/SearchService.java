package com.evenoven.api.search.service;

import com.evenoven.api.bakery.dto.response.BakerySummaryPageResponse;
import com.evenoven.api.bakery.dto.response.BakerySummaryResponse;
import com.evenoven.api.bakery.entity.Bakery;
import com.evenoven.api.bakery.repository.BakeryRepository;
import com.evenoven.api.user.dto.response.UserSummaryPageResponse;
import com.evenoven.api.user.dto.response.UserSummaryResponse;
import com.evenoven.api.user.entity.UserStatus;
import com.evenoven.api.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.stereotype.Service;

import java.util.List;

@Service
@RequiredArgsConstructor
public class SearchService {
    private final BakeryRepository bakeryRepository;
    private final UserRepository userRepository;

    public BakerySummaryPageResponse searchBakeries(String keyword, int page, int size) {
        Pageable pageable = PageRequest.of(page, size);

        Page<Bakery> bakeryPage =
                bakeryRepository.findByNameContainingIgnoreCase(keyword, pageable);

        return BakerySummaryPageResponse.from(
                bakeryPage.map(BakerySummaryResponse::from)
        );
    }

    public UserSummaryPageResponse searchUsers(String keyword, int page, int size) {
        Pageable pageable = PageRequest.of(page, size);

        Page<UserSummaryResponse> userPage = userRepository
                .findByNicknameContainingIgnoreCaseAndStatusNot(keyword, UserStatus.DELETED, pageable)
                .map(user -> new UserSummaryResponse(user.getId(), user.getNickname()));

        return UserSummaryPageResponse.from(userPage);
    }

    public List<String> getSearchSuggestions(String keyword, int size) {
        Pageable pageable = PageRequest.of(0, size);
        return bakeryRepository.findNameSuggestions(keyword, pageable);
    }
}
