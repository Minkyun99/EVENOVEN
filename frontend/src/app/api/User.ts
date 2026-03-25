import { apiFetchWithAuth } from "../../shared/auth/apiFetchWithAuth";
import type { UserInfo } from "../types/Auth";

interface UserResponse {
  success: boolean;
  code: string;
  message: string;
  data: UserInfo;
}

export const fetchUserProfile = async (userId: number | string): Promise<UserInfo> => {
  const response = await apiFetchWithAuth(`/api/v1/users/${userId}`, {
    method: "GET",
  });

  if (!response.ok) {
    throw new Error(`사용자 정보 조회 실패: ${response.status}`);
  }

  const json = (await response.json()) as UserResponse;
  return json.data;
};
