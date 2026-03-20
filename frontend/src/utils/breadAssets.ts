// src/utils/breadAssets.ts

/**
 * Vite의 import.meta.glob을 사용하여 assets/breads 폴더의 모든 PNG 이미지를 동적으로 가져옵니다.
 * 이 방식은 파일이 추가되거나 삭제될 때마다 개별적으로 import문을 수정할 필요가 없어 유지보수가 용이합니다.
 */
const breadGlobs = import.meta.glob("../app/assets/breads/*.png", { 
    eager: true, 
    import: "default" 
});

// 가져온 이미지 객체의 값(이미지 경로 문자열)들을 배열로 변환합니다.
export const BREAD_ICONS = Object.values(breadGlobs) as string[];

/**
 * 고유 식별자(seed)를 기반으로 일관된 빵 캐릭터 아이콘을 반환합니다.
 * @param seed 유저 ID 등 고유하게 식별 가능한 값 (숫자 또는 문자열)
 * @returns 배정된 캐릭터 이미지 경로
 */
export const getRandomBreadIcon = (seed: string | number): string => {
    if (BREAD_ICONS.length === 0) return "";
    
    // 문자열인 경우 해시값을 계산하거나, 숫자인 경우 그대로 사용하여 인덱스를 결정합니다.
    const seedNumber = typeof seed === "number" 
        ? seed 
        : seed.split("").reduce((acc, char) => acc + char.charCodeAt(0), 0);
        
    return BREAD_ICONS[seedNumber % BREAD_ICONS.length];
};
