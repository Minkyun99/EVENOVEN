import { buildAuthHeaders } from "./Common";
import type {
  RouteItem,
  SaveRouteRequest,
  SaveRouteResponse,
} from "../types/Route";

import { apiFetchWithAuth } from "../../shared/auth/apiFetchWithAuth";

export const saveRoute = async (
  payload: SaveRouteRequest
): Promise<SaveRouteResponse> => {
  const response = await apiFetchWithAuth("/api/v1/routes", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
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

export const getMyRoutes = async (): Promise<RouteItem[]> => {
  const response = await apiFetchWithAuth("/api/v1/users/me/routes", {
    method: "GET",
  });

  if (!response.ok) throw new Error("내 루트 목록 조회 실패");

  const text = await response.text();
  if (!text.trim()) return [];

  const data = JSON.parse(text);

  if (Array.isArray(data)) return data;
  if (data?.data) {
    if (Array.isArray(data.data)) return data.data;
    const nested = Object.values(data.data as Record<string, unknown>).find(Array.isArray);
    if (nested) return nested as RouteItem[];
  }

  return [];
};

export const getUserRoutes = async (userId: string | number): Promise<RouteItem[]> => {
  const response = await fetch(`/api/v1/users/${userId}/routes`, {
    method: "GET",
    headers: buildAuthHeaders(),
  });
  if (!response.ok) throw new Error("유저 루트 목록 조회 실패");
  const text = await response.text();
  if (!text.trim()) return [];
  const data = JSON.parse(text);
  if (Array.isArray(data)) return data;
  if (data?.data) {
    if (Array.isArray(data.data)) return data.data;
    const nested = Object.values(data.data as Record<string, unknown>).find(Array.isArray);
    if (nested) return nested as RouteItem[];
  }
  return [];
};

export const getRouteDetail = async (routeId: string | number): Promise<RouteItem> => {
  const response = await fetch(`/api/v1/routes/${routeId}`, {
    method: "GET",
    headers: buildAuthHeaders(false),
  });
  if (!response.ok) throw new Error("루트 상세 조회 실패");
  const data = await response.json();
  return data?.data ?? data;
};

export const updateRoute = async (routeId: string | number, payload: Partial<RouteItem>): Promise<any> => {
  const response = await fetch(`/api/v1/routes/${routeId}`, {
    method: "PATCH",
    headers: buildAuthHeaders(),
    body: JSON.stringify(payload),
  });
  if (!response.ok) throw new Error("루트 수정 실패");
  return response.json();
};

export const deleteRouteAPI = async (routeId: string | number): Promise<void> => {
  const response = await fetch(`/api/v1/routes/${routeId}`, {
    method: "DELETE",
    headers: buildAuthHeaders(),
  });
  if (!response.ok) throw new Error("루트 삭제 실패");
};
