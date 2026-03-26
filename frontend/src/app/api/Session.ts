import { apiFetchWithAuth } from "../../shared/auth/apiFetchWithAuth";
import type {
  ClaimSessionResponse,
  CreateSessionResponse,
} from "../types/Session";

interface CreateSessionParams {
  guestSessionKey?: string;
}

export const createSession = async (
  params?: CreateSessionParams | string
): Promise<string> => {
  const finalParams = typeof params === "string" ? { guestSessionKey: params } : params;
  const response = await apiFetchWithAuth("/api/v1/chat/sessions", {
    method: "POST",
    body: JSON.stringify(
      finalParams?.guestSessionKey ? { guestSessionKey: finalParams.guestSessionKey } : {}
    ),
  });

  if (!response.ok) {
    throw new Error("세션 생성 실패");
  }

  const data: CreateSessionResponse = await response.json();
  const sessionId = data?.data?.sessionId;

  if (!sessionId) {
    throw new Error("sessionId가 응답에 없습니다.");
  }

  return sessionId;
};

export const refreshSession = async (
  params?: CreateSessionParams
): Promise<string> => {
  return createSession(params);
};

export const claimGuestSession = async (
  guestSessionKey: string
): Promise<{ sessionId: string; merged: boolean }> => {
  const response = await apiFetchWithAuth("/api/v1/chat/sessions/claim", {
    method: "POST",
    body: JSON.stringify({ guestSessionKey }),
  });

  if (!response.ok) {
    throw new Error("게스트 세션 귀속 실패");
  }

  const data: ClaimSessionResponse = await response.json();
  const sessionId = data?.data?.sessionId;

  if (!sessionId) {
    throw new Error("claim 응답에 sessionId가 없습니다.");
  }

  return {
    sessionId,
    merged: Boolean(data.data.merged),
  };
};

export const endChatSession = async (sessionId: string): Promise<void> => {
  const response = await apiFetchWithAuth(`/api/v1/chat/sessions/${sessionId}`, {
    method: "DELETE",
  });

  if (!response.ok) {
    throw new Error("채팅 종료 실패");
  }
};

export const softEndChatSession = async (sessionId: string): Promise<void> => {
  const response = await apiFetchWithAuth(
    `/api/v1/chat/sessions/${sessionId}/soft-end`,
    {
      method: "POST",
    }
  );

  if (!response.ok) {
    throw new Error("소프트 종료 실패");
  }
};