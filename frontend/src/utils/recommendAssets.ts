// src/utils/recommendAssets.ts

/**
 * Vite의 import.meta.glob을 사용하여 assets/recommend 폴더의 모든 PNG 이미지를 동적으로 가져옵니다.
 */
const recommendGlobs = import.meta.glob("../app/assets/recommend/*.png", { 
    eager: true, 
    import: "default" 
});

// 가져온 이미지 객체의 값(이미지 경로 문자열)들을 배열로 변환합니다.
export const RECOMMEND_ICONS = Object.values(recommendGlobs) as string[];

/**
 * 추천 베이커리 아이콘을 랜덤으로 반환합니다.
 * @returns 랜덤 추천 베이커리 이미지 경로
 */
export const getRandomRecommendIcon = (): string => {
    if (RECOMMEND_ICONS.length === 0) return "";
    
    // 완전 랜덤으로 배정
    const randomIndex = Math.floor(Math.random() * RECOMMEND_ICONS.length);
    return RECOMMEND_ICONS[randomIndex];
};
