import type { BakeryDetail, BakeryDetailApiResponse } from "../../types/bakery";

const mockBakery: BakeryDetail = {
  id: "550e8400-e29b-41d4-a716-446655440000",
  name: "성심당 본점",
  slug: "sungsimdang-bonjeom",
  category: "베이커리",
  district: "중구",
  roadAddress: "대전광역시 중구 대종로 480",
  jibunAddress: "대전광역시 중구 은행동 145",
  phone: "1588-8069",
  url: "https://place.naver.com/restaurant/example",
  latitude: 36.3274,
  longitude: 127.4279,
  businessHours: {
    monday: "08:00 - 22:00",
    tuesday: "08:00 - 22:00",
    wednesday: "08:00 - 22:00",
    thursday: "08:00 - 22:00",
    friday: "08:00 - 22:00",
    saturday: "08:00 - 22:00",
    sunday: "08:00 - 22:00",
  },
  waitingPrediction: 15,
  rating: 4.9,
  keywordDetails: {
    튀김소보로: "바삭하고 달콤함",
    판타롱부추빵: "짭짤한 풍미",
  },
  createdAt: "2026-03-06T10:00:00",
  updatedAt: "2026-03-06T10:20:00",
};

export async function getBakery(id: string): Promise<BakeryDetail | null> {
  const useMock = process.env.NEXT_PUBLIC_USE_MOCK === "true";

  if (useMock) {
    return { ...mockBakery, id };
  }

  const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!apiBaseUrl) {
    throw new Error("NEXT_PUBLIC_API_BASE_URL이 설정되지 않았습니다.");
  }

  const res = await fetch(`${apiBaseUrl}/api/v1/bakeries/${id}`, {
    next: { revalidate: 3600 },
  });

  if (res.status === 404) return null;
  if (!res.ok) throw new Error("빵집 상세 조회 실패");

  const json: BakeryDetailApiResponse = await res.json();
  return json.data;
}