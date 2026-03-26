import { buildAuthHeaders } from "./Common";
import type {
  RouteItem,
  SaveRouteRequest,
  SaveRouteResponse,
} from "../types/Route";

import { apiFetchWithAuth } from "../../shared/auth/apiFetchWithAuth";

// 백엔드 응답 필드명을 프론트엔드 모델로 정규화
const normalizeRoute = (raw: any): RouteItem => {
  return {
    id: raw.routeId ?? raw.id,
    title: raw.title ?? "",
    description: raw.description ?? "",
    date: raw.createdAt
      ? typeof raw.createdAt === "string"
        ? raw.createdAt.split("T")[0]
        : raw.createdAt
      : raw.date ?? "",
    isPublic: raw.isPublic ?? false,
    bakeries: Array.isArray(raw.bakeries) ? raw.bakeries : [],
    ownerNickname: raw.ownerNickname ?? undefined,
    ownerUserId: raw.ownerUserId ?? undefined,
  };
};

const normalizeRouteList = (items: any[]): RouteItem[] =>
  items.map(normalizeRoute);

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
    return normalizeRouteList(data);
  }

  // 2) { data: [...] } 형태 반환
  if (Array.isArray(data?.data)) {
    return normalizeRouteList(data.data);
  }

  // 3) { data: { content: [...] } } 페이지 형태 반환
  if (Array.isArray(data?.data?.content)) {
    return normalizeRouteList(data.data.content);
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

  if (Array.isArray(data)) return normalizeRouteList(data);
  if (data?.data) {
    if (Array.isArray(data.data)) return normalizeRouteList(data.data);
    if (Array.isArray(data.data.content)) return normalizeRouteList(data.data.content);
    const nested = Object.values(data.data as Record<string, unknown>).find(Array.isArray);
    if (nested) return normalizeRouteList(nested as any[]);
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
  if (Array.isArray(data)) return normalizeRouteList(data);
  if (data?.data) {
    if (Array.isArray(data.data)) return normalizeRouteList(data.data);
    if (Array.isArray(data.data.content)) return normalizeRouteList(data.data.content);
    const nested = Object.values(data.data as Record<string, unknown>).find(Array.isArray);
    if (nested) return normalizeRouteList(nested as any[]);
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
  return normalizeRoute(data?.data ?? data);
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

