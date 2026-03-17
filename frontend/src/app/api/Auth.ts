import { buildAuthHeaders, getCookie } from "./Common";
import type { UserInfo } from "../types/Auth";

export const fetchMe = async (): Promise<UserInfo | null> => {
  const token = getCookie("access_token");
  if (!token) return null;

  const response = await fetch("/api/v1/users/me", {
    method: "GET",
    headers: buildAuthHeaders(),
  });

  if (!response.ok) {
    throw new Error("인증 실패");
  }

  return response.json();
};