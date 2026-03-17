import { buildAuthHeaders } from "./Common";
import type {
  RouteItem,
  SaveRouteRequest,
  SaveRouteResponse,
} from "../types/Route";

export const saveRoute = async (
  payload: SaveRouteRequest
): Promise<SaveRouteResponse> => {
  const response = await fetch("/api/v1/routes", {
    method: "POST",
    headers: buildAuthHeaders(),
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    throw new Error(`루트 저장 실패: ${response.status}`);
  }

  return response.json();
};

export const fetchRoutes = async (): Promise<RouteItem[]> => {
  const response = await fetch("/api/v1/routes", {
    method: "GET",
    headers: buildAuthHeaders(false),
  });

  if (!response.ok) {
    throw new Error(`루트 목록 조회 실패: ${response.status}`);
  }

  const data = await response.json();

  // 백엔드 응답 형식에 맞게 조정
  // 1) 배열 직접 반환
  if (Array.isArray(data)) {
    return data;
  }

  // 2) { data: [...] } 형태 반환
  if (Array.isArray(data?.data)) {
    return data.data;
  }

  return [];
};


