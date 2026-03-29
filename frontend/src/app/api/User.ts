import { apiFetchWithAuth } from "../../shared/auth/apiFetchWithAuth";
import type { UserInfo } from "../types/Auth";
import type { Bakery } from "../types/Bakery";

interface UserResponse {
  success: boolean;
  code: string;
  message: string;
  data: UserInfo;
}

export const fetchUserProfile = async (userId: number | string): Promise<UserInfo> => {
  const response = await apiFetchWithAuth(`/api/v1/users/${userId}`, {
    method: "GET",
  });

  if (!response.ok) {
    throw new Error(`사용자 정보 조회 실패: ${response.status}`);
  }

  const json = (await response.json()) as UserResponse;
  return json.data;
};

export interface UserRecommendationResponse {
  bakeries: Bakery[];
}

export const fetchUserRecommendation = async (
  userId: number | string
): Promise<UserRecommendationResponse> => {
  const response = await apiFetchWithAuth(
    `/api/v1/users/${userId}/recommendation`,
    {
      method: "GET",
    }
  );

  if (!response.ok) {
    throw new Error(`추천 목록 조회 실패: ${response.status}`);
  }

  const result = await response.json();
  const raw = result.data;

  // 백엔드 bakery rating 필드 정규화
  // rating(통합) > userRate > textRate > floatRate 순으로 유효한 값을 사용
  const normalizeBakeryRating = (b: any): any => {
    const r =
      b?.rating ??
      b?.userRate ??
      b?.textRate ??
      b?.floatRate ??
      b?.avgRating ??
      b?.averageRating ??
      0;
    return { ...b, rating: Number(r) };
  };

  return {
    ...raw,
    bakeries: Array.isArray(raw?.bakeries)
      ? raw.bakeries.map(normalizeBakeryRating)
      : [],
  };
};