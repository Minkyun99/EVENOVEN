package com.evenoven.api.chat.repository;

import com.evenoven.api.chat.entity.ChatSession;
import com.evenoven.api.chat.entity.ChatSessionStatus;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

public interface ChatSessionRepository extends JpaRepository<ChatSession, UUID> {

    // 특정 회원(user)의 “가장 최근 활성 채팅 세션 1개” 가져오기
    Optional<ChatSession> findFirstByUser_IdAndStatusOrderByCreatedAtDesc(Long userId, ChatSessionStatus status);

    // 비회원(게스트)의 가장 최근 활성 채팅 세션 가져오기
    Optional<ChatSession> findFirstByGuestSessionKeyAndStatusOrderByCreatedAtDesc(UUID guestSessionKey, ChatSessionStatus status);

    // 비회원(게스트)의 가장 최근 채팅 세션 가져오기
    Optional<ChatSession> findFirstByGuestSessionKeyOrderByCreatedAtDesc(UUID guestSessionKey);

    // 특정 세션이 해당 유저의 것인지 검증하면서 조회 (남의 세션 접근 방지)
    Optional<ChatSession> findByIdAndUser_Id(UUID sessionId, Long userId);

    // 비회원 세션 검증 + 조회 (비로그인 상태에서 특정 채팅방 접근할 때, 비회원도 세션 탈취 못하게 막는 장치)
    Optional<ChatSession> findByIdAndGuestSessionKey(UUID sessionId, UUID guestSessionKey);

    // 회원 탈퇴 시 해당 유저의 모든 채팅 세션 조회
    List<ChatSession> findAllByUser_Id(Long userId);

}
