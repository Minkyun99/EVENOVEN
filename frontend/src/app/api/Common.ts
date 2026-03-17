export const getCookie = (name: string): string | null => {
  const cookies = document.cookie.split("; ");

  for (const cookie of cookies) {
    const [key, ...rest] = cookie.split("=");
    const value = rest.join("=");

    if (key === name) {
      return decodeURIComponent(value);
    }
  }

  return null;
};

export const buildAuthHeaders = (withJson = true): HeadersInit => {
  const token = getCookie("access_token");
  const headers: Record<string, string> = {};

  if (withJson) {
    headers["Content-Type"] = "application/json";
  }

  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  return headers;
};