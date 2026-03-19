import { cookies } from "next/headers";
import type { CurrentUser, MeApiResponse } from "@/types/auth";

export async function getCurrentUser(): Promise<CurrentUser | null> {
  const useMock = process.env.NEXT_PUBLIC_USE_MOCK === "true";

  if (useMock) {
    return {
      userId: 12,
      nickname: "바삭한에그타르트",
      createdAt: "2026-03-06T10:00:00",
      updatedAt: "2026-03-06T10:20:00",
    };
  }

  const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!apiBaseUrl) {
    throw new Error("NEXT_PUBLIC_API_BASE_URL이 설정되지 않았습니다.");
  }

  const cookieStore = await cookies();
  const cookieHeader = cookieStore.toString();

  const res = await fetch(`${apiBaseUrl}/api/v1/users/me`, {
    method: "GET",
    headers: {
      Cookie: cookieHeader,
    },
    cache: "no-store",
  });

  if (res.status === 401 || res.status === 404) {
    return null;
  }

  if (!res.ok) {
    throw new Error("현재 사용자 조회 실패");
  }

  const json: MeApiResponse = await res.json();
  return json.data;
}