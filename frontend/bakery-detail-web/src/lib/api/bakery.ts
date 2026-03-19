import type { Bakery } from "../../types/bakery";

const mockBakery: Bakery = {
  id: "550e8400-e29b-41d4-a716-446655440000",
  name: "성심당 본점",
  slug: "sungsimdang-bonjeom",
  address: "대전광역시 중구 대종로 480",
  rating: 4.9,
  keywords: "튀김소보로, 판타롱부추빵",
  hours: "08:00 - 22:00",
  phone: "1588-8069",
  waitingTime: {
    평일: "15분",
    주말: "40분",
  },
  tags: ["대전빵집", "튀김소보로", "성심당"],
  description:
    "대전을 대표하는 베이커리로, 다양한 시그니처 빵과 높은 방문 수요를 자랑합니다.",
  images: [],
};

export async function getBakery(id: string): Promise<Bakery | null> {
  const useMock = process.env.NEXT_PUBLIC_USE_MOCK === "true";

  if (useMock) {
    return {
      ...mockBakery,
      id,
    };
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

  const json = await res.json();

  if ("data" in json) {
    return json.data;
  }

  return json;
}