import { tokenStorage } from "./tokenStorage";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8080";

export async function apiFetchWithAuth(
  input: string,
  init: RequestInit = {}
): Promise<Response> {
  const accessToken = tokenStorage.getAccessToken();
  const headers = new Headers(init.headers || {});
  
  if (init.body && typeof init.body === "string" && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  let response = await fetch(`${API_BASE_URL}${input}`, {
    ...init,
    headers,
    credentials: "include",
  });

  if (response.status === 401) {
    const refreshToken = tokenStorage.getRefreshToken();

    if (!refreshToken) {
      tokenStorage.clearTokens();
      return response;
    }

    const refreshResponse = await fetch(
      `${API_BASE_URL}/api/v1/auth/token/refresh`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ refreshToken }),
        credentials: "include",
      }
    );

    if (!refreshResponse.ok) {
      tokenStorage.clearTokens();
      return response;
    }

    const refreshJson = await refreshResponse.json();
    const tokens = refreshJson?.data;

    if (!tokens?.accessToken || !tokens?.refreshToken) {
      tokenStorage.clearTokens();
      return response;
    }

    tokenStorage.setTokens(tokens.accessToken, tokens.refreshToken);

    const retryHeaders = new Headers(init.headers || {});
    retryHeaders.set("Authorization", `Bearer ${tokens.accessToken}`);

    response = await fetch(`${API_BASE_URL}${input}`, {
      ...init,
      headers: retryHeaders,
      credentials: "include",
    });
  }

  return response;
}