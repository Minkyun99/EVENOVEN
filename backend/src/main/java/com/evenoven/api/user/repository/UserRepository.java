package com.evenoven.api.user.repository;

import com.evenoven.api.auth.entity.OAuthProvider;
import com.evenoven.api.user.entity.User;
import com.evenoven.api.user.entity.UserStatus;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Optional;

public interface UserRepository extends JpaRepository<User, Long> {
    Optional<User> findByOauthProviderAndOauthProviderId(
            OAuthProvider oauthProvider,
            String oauthProviderId
    );

    Optional<User> findByNickname(String nickname);

    boolean existsByNickname(String nickname);

    // 닉네임 검색 (탈퇴 사용자 제외)
    Page<User> findByNicknameContainingIgnoreCaseAndStatusNot(String keyword, UserStatus status, Pageable pageable);
}
