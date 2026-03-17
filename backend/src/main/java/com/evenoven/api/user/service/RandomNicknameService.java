package com.evenoven.api.user.service;

import com.evenoven.api.user.repository.UserRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.concurrent.ThreadLocalRandom;

@Service
@RequiredArgsConstructor
public class RandomNicknameService {

    private final UserRepository userRepository;

    private static final String[] ADJECTIVES = {
            "따뜻한", "뜨거운", "갓 구운", "신선한", "폭신한", "보송보송한",
            "쫄깃한", "바삭한", "파삭한", "부드러운", "촉촉한", "퍽퍽한",
            "거친", "묵직한", "고소한", "달콤한", "담백한", "짭짤한",
            "신맛이 나는", "시큼한", "풍부한", "향긋한", "노릇노릇한",
            "탐스러운", "먹음직스러운", "마른", "딱딱한", "매끈한", "겉바속촉", "눅눅한",
            "초코", "모찌", "딸기", "두바이", "블루베리", "망고", "무화과", "아이스크림",
            "젤라또", "민트초코", "민트", "소금", "치즈", "체리", "귤", "밤",
            "라즈베리", "말차", "에그"
    };
    private static final String[] NOUNS = {
            "밀가루", "효모", "이스트", "버터", "우유", "설탕", "소금", "계란",
            "반죽", "오븐", "베이커리", "빵집", "제빵사", "식빵", "바게트",
            "크루아상", "베이글", "모닝빵", "도넛", "케이크", "사워도우",
            "깜빠뉴", "크러스트", "겉껍질", "속살", "빵조각", "기포", "트레이", "크림브륄레",
            "쫀득쿠키", "두딱강", "마카롱", "모찌", "샌드위치", "패스츄리", "파이",
            "몽블랑", "카스테라", "마들렌", "티라미수", "토스트", "브리또", "크로크무슈", "크레페",
            "컵케익", "머핀", "포카치아", "핫도그", "찹쌀떡", "감자빵", "허니브레드", "소보로",
            "맘모스", "참깨빵", "붓세", "데니쉬", "크룽지", "쿠키", "사브레", "랑그드샤",
            "프레첼", "롤케익", "시루"
    };

    public String generateUniqueNickname() {
        String nickname;
        do {
            nickname = generateNickname();
        } while (userRepository.existsByNickname(nickname));

        return nickname;
    }

    private String generateNickname() {
        String adjective = ADJECTIVES[ThreadLocalRandom.current().nextInt(ADJECTIVES.length)];
        String noun = NOUNS[ThreadLocalRandom.current().nextInt(NOUNS.length)];
        int number = ThreadLocalRandom.current().nextInt(100, 1000);

        return adjective + noun + number;
    }

}
