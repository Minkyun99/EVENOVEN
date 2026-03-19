// src/api/Bakery.ts
import { buildAuthHeaders } from "./Common";
import type { BakeryDetail } from "../types/Bakery";

export const fetchBakeryDetail = async (
  id: number | string,
  slug?: string
): Promise<BakeryDetail> => {
  const query = slug ? `?slug=${encodeURIComponent(slug)}` : "";
  const response = await fetch(`/api/v1/bakeries/${id}${query}`, {
    method: "GET",
    headers: buildAuthHeaders(),
  });

  if (!response.ok) {
    throw new Error("빵집 상세 정보 불러오기 실패");
  }

  return response.json();
};

export const fetchBakeryList = async (): Promise<BakeryDetail[]> => {
  const response = await fetch("/api/v1/bakeries", {
    method: "GET",
    headers: buildAuthHeaders(),
  });

  if (!response.ok) {
    throw new Error("빵집 목록 불러오기 실패");
  }

  return response.json();
};