package com.evenoven.api.global.init;

import com.evenoven.api.chat.entity.ChatMessage;
import com.evenoven.api.chat.entity.ChatSession;
import com.evenoven.api.chat.repository.ChatMessageRepository;
import com.evenoven.api.chat.repository.ChatSessionRepository;
import com.evenoven.api.user.entity.User;
import com.evenoven.api.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.Profile;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import java.util.UUID;

/**
 * 로컬 환경 Swagger 테스트용 채팅 mock 데이터 초기화.
 * - 게스트 세션 1개 (guestSessionKey 고정)
 * - 회원 세션 1개 (첫 번째 유저 사용)
 * - 각 세션에 메시지 3개씩
 */
@Slf4j
@Component
@Profile("local")
@Order(20)
@RequiredArgsConstructor
public class ChatDataInitializer implements ApplicationRunner {

    // Swagger UI에서 복붙해서 테스트할 수 있는 고정 UUID
    public static final UUID GUEST_SESSION_KEY = UUID.fromString("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee");

    private final ChatSessionRepository chatSessionRepository;
    private final ChatMessageRepository chatMessageRepository;
    private final UserRepository userRepository;

    @Override
    @Transactional
    public void run(ApplicationArguments args) {
        // 특정 guestSessionKey로 이미 초기화됐는지 확인
        if (chatSessionRepository.findFirstByGuestSessionKeyOrderByCreatedAtDesc(GUEST_SESSION_KEY).isPresent()) {
            log.info("[ChatDataInitializer] 채팅 mock 데이터 이미 존재. 건너뜀.");
            return;
        }

        // 1. 게스트 세션
        ChatSession guestSession = ChatSession.createGuest(GUEST_SESSION_KEY);
        chatSessionRepository.save(guestSession);

        chatMessageRepository.save(ChatMessage.user(guestSession, "대전에서 소금빵 맛있는 곳 추천해줘", null));
        chatMessageRepository.save(ChatMessage.assistant(guestSession,
                "대전에서 소금빵으로 유명한 곳은 성심당 본점과 카페 베이크가 있어요! 성심당은 대전 중구에 위치해 있으며 대표 메뉴인 소금빵이 늘 인기입니다."));
        chatMessageRepository.save(ChatMessage.user(guestSession, "주차 가능해?", null));

        guestSession.touchLastMessageAt();
        log.info("[ChatDataInitializer] 게스트 세션 생성: sessionId={}, guestSessionKey={}", guestSession.getId(), GUEST_SESSION_KEY);

        // 2. 회원 세션 (유저가 있을 때만)
        userRepository.findAll().stream().findFirst().ifPresent(user -> {
            ChatSession userSession = ChatSession.createUser(user);
            chatSessionRepository.save(userSession);

            chatMessageRepository.save(ChatMessage.user(userSession, "성수동에서 크루아상 맛집 알려줘", null));
            chatMessageRepository.save(ChatMessage.assistant(userSession,
                    "성수동 크루아상 맛집으로는 르빵과 밀도를 추천드려요. 르빵은 성수역 5분 거리에 있으며 버터 크루아상이 특히 인기입니다."));
            chatMessageRepository.save(ChatMessage.user(userSession, "영업시간은?", null));

            userSession.touchLastMessageAt();
            log.info("[ChatDataInitializer] 회원 세션 생성: sessionId={}, userId={}", userSession.getId(), user.getId());
        });
    }
}
