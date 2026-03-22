import { buildAuthHeaders } from "./Common";
import type { ApiResponse, BakeryDetail } from "../types/Bakery";

export const fetchBakeryDetail = async (
  id: string
): Promise<BakeryDetail> => {
  const response = await fetch(`/api/v1/bakeries/${id}`, {
    method: "GET",
    headers: buildAuthHeaders(),
  });

  if (!response.ok) {
    throw new Error("빵집 상세 정보 불러오기 실패");
  }

  const json: ApiResponse<BakeryDetail> = await response.json();
  return json.data;
};