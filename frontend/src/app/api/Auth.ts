import type { UserInfo } from "../types/Auth";
import { apiFetchWithAuth } from "../../shared/auth/apiFetchWithAuth";

interface MeResponse {
  success: boolean;
  code: string;
  message: string;
  data: UserInfo;
}

async function safeParseJson<T>(response: Response): Promise<T | null> {
  const text = await response.text();

  if (!text) return null;

  try {
    return JSON.parse(text) as T;
  } catch (error) {
    console.error("JSON 파싱 실패:", error);
    return null;
  }
}

export const fetchMe = async (): Promise<UserInfo | null> => {
  const response = await apiFetchWithAuth("/api/v1/users/me", {
    method: "GET",
    headers: {
      Accept: "application/json",
    },
  });

  if (response.status === 401 || response.status === 404) {
    return null;
  }

  if (!response.ok) {
    throw new Error(`사용자 정보 조회 실패: ${response.status}`);
  }

  const json = await safeParseJson<MeResponse>(response);

  if (!json?.data) return null;

  return {
    userId: json.data.userId,
    nickname: json.data.nickname,
    createdAt: json.data.createdAt,
    updatedAt: json.data.updatedAt,
  };
};