import type { BakeryDetail, BakeryDetailApiResponse } from "../../types/bakery";

const getApiBaseUrl = () => {
  const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!apiBaseUrl) {
    throw new Error("NEXT_PUBLIC_API_BASE_URL 환경 변수가 설정되어 있지 않습니다.");
  }
  return apiBaseUrl.replace(/\/$/, "");
};

export async function getBakery(id: string): Promise<BakeryDetail | null> {
  const apiBaseUrl = getApiBaseUrl();
  const response = await fetch(`${apiBaseUrl}/api/v1/bakeries/${encodeURIComponent(id)}`, {
    next: { revalidate: 3600 },
  });

  if (response.status === 404) {
    return null;
  }

  if (!response.ok) {
    throw new Error("빵집 상세를 가져오는 데 실패했습니다.");
  }

  const json: BakeryDetailApiResponse = await response.json();
  return json.data;
}
