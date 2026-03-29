import type { RouteItem, SaveRouteResponse } from "../types/Route";
import { apiFetchWithAuth } from "../../shared/auth/apiFetchWithAuth";
import { buildAuthHeaders } from "./Common";

// ─── 빵집 응답 정규화 ──────────────────────────────────────────────────────────
// 백엔드 RouteBakery 응답은 { bakery: {...}, sequence: N } 중첩 구조이거나
// bakery 필드가 flat하게 내려올 수 있음. 두 경우를 모두 처리.
const normalizeBakery = (raw: any): any => {
  const b = raw?.bakery ?? raw;
  return {
    id: b.id ?? b.bakeryId,
    name: b.name ?? "",
    category: b.category ?? "",
    district: b.district ?? "",
    roadAddress: b.roadAddress ?? b.road_address ?? b.address ?? "",
    jibunAddress: b.jibunAddress ?? b.jibun_address ?? "",
    slug: b.slug ?? "",
    latitude: b.latitude ?? b.lat ?? 0,
    longitude: b.longitude ?? b.lng ?? b.lon ?? 0,
    rating: b.rating ?? 0,
    phone: b.phone ?? "",
  };
};

// ─── 루트 응답 정규화 ─────────────────────────────────────────────────────────
const normalizeRoute = (raw: any): RouteItem => {
  const rawBakeries: any[] = Array.isArray(raw.bakeries)
    ? raw.bakeries
    : Array.isArray(raw.routeBakeries)
      ? raw.routeBakeries
      : [];

  return {
    id: raw.routeId ?? raw.id,
    title: raw.title ?? "",
    description: raw.description ?? "",
    date: raw.createdAt
      ? typeof raw.createdAt === "string"
        ? raw.createdAt.split("T")[0]
        : String(raw.createdAt)
      : (raw.date ?? ""),
    isPublic: raw.isPublic ?? false,
    bakeries: rawBakeries.map(normalizeBakery),
    ownerNickname: raw.ownerNickname ?? undefined,
    ownerUserId: raw.ownerUserId ?? undefined,
  };
};

const normalizeRouteList = (items: any[]): RouteItem[] =>
  items.map(normalizeRoute);

// ─── 응답에서 루트 배열 추출 (여러 응답 형태 대응) ──────────────────────────
const extractRouteList = (data: any): RouteItem[] => {
  if (Array.isArray(data)) return normalizeRouteList(data);
  if (Array.isArray(data?.data)) return normalizeRouteList(data.data);
  if (Array.isArray(data?.data?.content)) return normalizeRouteList(data.data.content);
  if (data?.data && typeof data.data === "object") {
    const nested = Object.values(data.data as Record<string, unknown>).find(Array.isArray);
    if (nested) return normalizeRouteList(nested as any[]);
  }
  return [];
};

// ─── API 함수 ─────────────────────────────────────────────────────────────────

export interface RoutePageResponse {
  items: RouteItem[];
  page: number;
  totalPages: number;
  totalElements: number;
  hasNext: boolean;
}

const extractRoutePage = (data: any): RoutePageResponse => {
  const content = Array.isArray(data?.data?.content) ? data.data.content : [];
  return {
    items: normalizeRouteList(content),
    page: data?.data?.page ?? 0,
    totalPages: data?.data?.totalPages ?? 1,
    totalElements: data?.data?.totalElements ?? content.length,
    hasNext: data?.data?.hasNext ?? false,
  };
};

/** 루트 저장 (POST /api/v1/routes) — 인증 필요 */
export const saveRoute = async (payload: {
  title: string;
  bakeryIds: string[];
}): Promise<SaveRouteResponse> => {
  const response = await apiFetchWithAuth("/api/v1/routes", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw new Error(`루트 저장 실패 (${response.status})${text ? ": " + text : ""}`);
  }

  return response.json();
};

/** 내 루트 목록 (GET /api/v1/users/me/routes) — 인증 필요 */
export const getMyRoutes = async (
  page: number = 0,
  size: number = 5
): Promise<RoutePageResponse> => {
  const response = await apiFetchWithAuth(
    `/api/v1/users/me/routes?page=${page}&size=${size}`,
    { method: "GET" }
  );

  if (!response.ok) throw new Error("내 루트 목록 조회 실패");

  const text = await response.text();
  if (!text.trim()) {
    return {
      items: [],
      page: 0,
      totalPages: 1,
      totalElements: 0,
      hasNext: false,
    };
  }

  return extractRoutePage(JSON.parse(text));
};

/** 특정 유저의 루트 목록 (GET /api/v1/users/{userId}/routes) */
export const getUserRoutes = async (
  userId: string | number,
  page: number = 0,
  size: number = 5
): Promise<RoutePageResponse> => {
  const response = await apiFetchWithAuth(
    `/api/v1/users/${userId}/routes?page=${page}&size=${size}`,
    { method: "GET" }
  );

  if (!response.ok) throw new Error("유저 루트 목록 조회 실패");

  const text = await response.text();
  if (!text.trim()) {
    return {
      items: [],
      page: 0,
      totalPages: 1,
      totalElements: 0,
      hasNext: false,
    };
  }

  return extractRoutePage(JSON.parse(text));
};

/** 루트 상세 (GET /api/v1/routes/{routeId}) */
export const getRouteDetail = async (routeId: string | number): Promise<RouteItem> => {
  const response = await fetch(`/api/v1/routes/${routeId}`, {
    method: "GET",
    headers: buildAuthHeaders(false),
  });

  if (!response.ok) throw new Error("루트 상세 조회 실패");

  const data = await response.json();
  return normalizeRoute(data?.data ?? data);
};

/** 루트 수정 (PATCH /api/v1/routes/{routeId}) — 인증 필요 */
export const updateRoute = async (
  routeId: string | number,
  payload: { title?: string; isPublic?: boolean; bakeryIds?: (string | number)[] }
): Promise<any> => {
  const response = await apiFetchWithAuth(`/api/v1/routes/${routeId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    const text = await response.text().catch(() => "");
    throw new Error(`루트 수정 실패 (${response.status})${text ? ": " + text : ""}`);
  }

  const text = await response.text();
  return text ? JSON.parse(text) : null;
};

/** 루트 삭제 (DELETE /api/v1/routes/{routeId}) — 인증 필요 */
export const deleteRouteAPI = async (routeId: string | number): Promise<void> => {
  const response = await apiFetchWithAuth(`/api/v1/routes/${routeId}`, {
    method: "DELETE",
  });

  if (!response.ok) throw new Error("루트 삭제 실패");
};

/** 루트 목록 공개 조회 (GET /api/v1/routes) — 비인증 가능 */
export const fetchRoutes = async (): Promise<RouteItem[]> => {
  const response = await fetch("/api/v1/routes", {
    method: "GET",
    headers: buildAuthHeaders(false),
  });

  if (!response.ok) throw new Error(`루트 목록 조회 실패: ${response.status}`);

  return extractRouteList(await response.json());
};