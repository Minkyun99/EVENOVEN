// src/app/pages/KakaoCallback.tsx

import { useEffect } from "react";
import { useNavigate } from "react-router";
import axios from "axios";

import { tokenStorage } from "../../shared/auth/tokenStorage";
import { fetchMe } from "../api/Auth";
import { useUserStore } from "../../store/User";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8080";

const GUEST_SESSION_KEY_STORAGE = "guest_session_key";
const CHAT_SESSION_ID_STORAGE = "chat_session_id";
const GUEST_CHAT_LOCKED_STORAGE = "guest_chat_locked";

interface KakaoLoginResponse {
  success: boolean;
  code: string;
  message: string;
  data: {
    accessToken: string;
    refreshToken: string;
  };
}

interface ClaimSessionResponse {
  success?: boolean;
  code?: string;
  message?: string;
  data?: {
    sessionId?: string;
    merged?: boolean;
  };
}

const claimGuestSession = async (
  guestSessionKey: string
): Promise<{ sessionId: string; merged: boolean }> => {
  const response = await fetch("/api/v1/chat/sessions/claim", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${tokenStorage.getAccessToken()}`,
    },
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
    merged: Boolean(data?.data?.merged),
  };
};

export default function KakaoCallback() {
  const navigate = useNavigate();
  const setUser = useUserStore((state) => state.setUser);
  const setIsAuthLoading = useUserStore((state) => state.setIsAuthLoading);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const code = params.get("code");

    if (!code) {
      console.error("인가 코드가 존재하지 않습니다.");
      navigate("/login", { replace: true });
      return;
    }

    void sendCodeToBackend(code);
  }, [navigate]);

  const sendCodeToBackend = async (code: string) => {
    try {
      setIsAuthLoading(true);

      const response = await axios.post<KakaoLoginResponse>(
        `${API_BASE_URL}/api/v1/auth/oauth/kakao`,
        { code },
        { withCredentials: true }
      );

      const accessToken = response.data?.data?.accessToken;
      const refreshToken = response.data?.data?.refreshToken;

      if (!accessToken || !refreshToken) {
        throw new Error("토큰이 응답에 없습니다.");
      }

      tokenStorage.setTokens(accessToken, refreshToken);

      const me = await fetchMe();
      setUser(me);

      const guestSessionKey = localStorage.getItem(GUEST_SESSION_KEY_STORAGE);

      if (guestSessionKey) {
        try {
          const claimed = await claimGuestSession(guestSessionKey);

          // 핵심: claim 이후 chat_session_id를 새 sessionId로 갱신
          localStorage.setItem(CHAT_SESSION_ID_STORAGE, claimed.sessionId);

          // 게스트 1회 제한 상태 해제
          localStorage.removeItem(GUEST_CHAT_LOCKED_STORAGE);
        } catch (error) {
          console.error("게스트 세션 귀속 실패:", error);
        }
      }

      const redirectParam = new URLSearchParams(window.location.search).get(
        "redirect"
      );
      const sessionRedirect = sessionStorage.getItem("loginRedirect");
      const redirectPath = redirectParam || sessionRedirect || "/";

      sessionStorage.removeItem("loginRedirect");

      navigate(redirectPath, { replace: true });
    } catch (error) {
      console.error("로그인 API 통신 에러:", error);

      tokenStorage.clearTokens();
      setUser(null);

      alert("로그인 처리 중 문제가 발생했습니다.");
      navigate("/login", { replace: true });
    } finally {
      setIsAuthLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col items-center justify-center">
      <div className="animate-spin rounded-full h-12 w-12 border-t-2 border-b-2 border-primary mb-4" />
      <p className="text-lg font-medium text-primary">
        카카오 계정을 확인하고 있습니다...
      </p>
    </div>
  );
}