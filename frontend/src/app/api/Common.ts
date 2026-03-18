import { tokenStorage } from "../../shared/auth/tokenStorage";

export const buildAuthHeaders = (withJson = true): HeadersInit => {
  const token = tokenStorage.getAccessToken();
  const headers: Record<string, string> = {};

  if (withJson) {
    headers["Content-Type"] = "application/json";
  }

  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  return headers;
};