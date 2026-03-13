package com.evenoven.api.user.repository;

import com.evenoven.api.auth.entity.OAuthProvider;
import com.evenoven.api.user.entity.User;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.Optional;

public interface UserRepository extends JpaRepository<User, Long> {
    Optional<User> findByOauthProviderAndOauthProviderId(
            OAuthProvider oauthProvider,
            String oauthProviderId
    );

    Optional<User> findByNickname(String nickname);

    boolean existsByNickname(String nickname);
}
