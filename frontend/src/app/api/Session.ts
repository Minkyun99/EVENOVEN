import { buildAuthHeaders } from "./Common";
import type { SessionResponse } from "../types/Session";

export const createSession = async (): Promise<string> => {
  const response = await fetch("/api/v1/sessions", {
    method: "POST",
    headers: buildAuthHeaders(),
  });

  if (!response.ok) {
    throw new Error("세션 생성 실패");
  }

  const data: SessionResponse = await response.json();
  const sessionId = data.session_id ?? data.id;

  if (!sessionId) {
    throw new Error("세션 id가 없습니다.");
  }

  return sessionId;
};

export const refreshSession = async (): Promise<string> => {
  const response = await fetch("/api/v1/sessions", {
    method: "POST",
    headers: buildAuthHeaders(),
  });

  if (!response.ok) {
    throw new Error("세션 재발급 실패");
  }

  const data: SessionResponse = await response.json();
  const sessionId = data.session_id ?? data.id;

  if (!sessionId) {
    throw new Error("새 session_id가 없습니다.");
  }

  return sessionId;
};