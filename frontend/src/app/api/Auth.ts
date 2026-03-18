import { buildAuthHeaders } from "./Common";
import type { UserInfo } from "../types/Auth";
import { tokenStorage } from "../../shared/auth/tokenStorage";

export const fetchMe = async (): Promise<UserInfo | null> => {
  const token = tokenStorage.getAccessToken();
  if (!token) return null;

  const response = await fetch("/api/v1/users/me", {
    method: "GET",
    headers: buildAuthHeaders(false),
  });

  if (response.status === 401) {
    return null;
  }

  if (!response.ok) {
    throw new Error("인증 실패");
  }

  return response.json();
};