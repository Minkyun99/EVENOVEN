import { tokenStorage } from "./tokenStorage";

export async function apiFetchWithAuth(
  url: string,
  options: RequestInit = {}
) {
  const accessToken = tokenStorage.getAccessToken();

  return fetch(url, {
    ...options,
    headers: {
      ...(options.headers || {}),
      ...(accessToken
        ? {
            Authorization: `Bearer ${accessToken}`,
          }
        : {}),
    },
    credentials: "include", // 쿠키까지 같이 보냄
  });
}