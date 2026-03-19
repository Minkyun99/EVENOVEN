import type { UserInfo } from "../types/Auth";
import { tokenStorage } from "../../shared/auth/tokenStorage";

async function safeParseJson(response: Response) {
  const text = await response.text();

  if (!text) {
    return null;
  }

  try {
    return JSON.parse(text);
  } catch (error) {
    console.error("JSON 파싱 실패:", error);
    return null;
  }
}

export const fetchMe = async (): Promise<UserInfo | null> => {
  const accessToken = tokenStorage.getAccessToken();

  if (!accessToken) {
    return null;
  }

  const response = await fetch("/api/v1/users/me", {
    method: "GET",
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });

  if (response.status === 401) {
    return null;
  }

  if (!response.ok) {
    throw new Error(`사용자 정보 조회 실패: ${response.status}`);
  }

  const json = await safeParseJson(response);

  if (!json) {
    return null;
  }

  // 백엔드가 { data: {...} } 구조일 수도 있고, 바로 유저 객체를 줄 수도 있음
  return json.data ?? json;
};