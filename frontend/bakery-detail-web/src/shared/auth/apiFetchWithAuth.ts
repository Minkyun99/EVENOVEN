import { tokenStorage } from "./tokenStorage";

function getApiBaseUrl() {
  const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!apiBaseUrl) {
    throw new Error("NEXT_PUBLIC_API_BASE_URL이 설정되지 않았습니다.");
  }
  return apiBaseUrl;
}

export async function apiFetchWithAuth(
  input: string,
  init: RequestInit = {}
): Promise<Response> {
  const accessToken = tokenStorage.getAccessToken();
  const apiBaseUrl = getApiBaseUrl();

  const headers = new Headers(init.headers || {});

  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  let response = await fetch(`${apiBaseUrl}${input}`, {
    ...init,
    headers,
  });

  if (response.status === 401) {
    const refreshToken = tokenStorage.getRefreshToken();

    if (!refreshToken) {
      tokenStorage.clearTokens();
      return response;
    }

    const refreshResponse = await fetch(
      `${apiBaseUrl}/api/v1/auth/token/refresh`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ refreshToken }),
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

    response = await fetch(`${apiBaseUrl}${input}`, {
      ...init,
      headers: retryHeaders,
    });
  }

  return response;
}