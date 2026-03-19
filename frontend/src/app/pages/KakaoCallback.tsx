import { useEffect } from "react";
import { useNavigate } from "react-router";
import axios from "axios";
import { tokenStorage } from "../../shared/auth/tokenStorage";
import { fetchMe } from "../api/Auth";
import { useUserStore } from "../../store/User";

/**
 * 백엔드 API 응답 구조
 */
interface KakaoLoginResponse {
  success: boolean;
  code: string;
  message: string;
  data: {
    accessToken: string;
    refreshToken: string;
  };
}

export default function KakaoCallback() {
  const navigate = useNavigate();
  const setUser = useUserStore((state) => state.setUser);
  const setIsAuthLoading = useUserStore((state) => state.setIsAuthLoading);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const code = params.get("code");

    if (code) {
      sendCodeToBackend(code);
    } else {
      console.error("인가 코드가 존재하지 않습니다.");
      navigate("/login", { replace: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [navigate]);

  const sendCodeToBackend = async (code: string) => {
    try {
      setIsAuthLoading(true);

      const response = await axios.post<KakaoLoginResponse>(
        "/api/v1/auth/oauth/kakao",
        { code },
        {
          withCredentials: true,
        }
      );

      if (response.status !== 200 || !response.data?.data) {
        throw new Error("로그인 응답이 올바르지 않습니다.");
      }

      const { accessToken, refreshToken } = response.data.data;

      if (!accessToken || !refreshToken) {
        throw new Error("토큰이 응답에 없습니다.");
      }

      // 1) 로그인 성공 시 토큰 저장
      tokenStorage.setTokens(accessToken, refreshToken);

      // 2) 사용자 정보 조회는 시도하되, 실패해도 로그인 자체는 유지
      try {
        const me = await fetchMe();
        setUser(me);
      } catch (meError) {
        console.error("fetchMe 실패:", meError);
        // 여기서 로그인 전체를 실패 처리하지 않음
      }

      const redirectPath = sessionStorage.getItem("loginRedirect") || "/";
      sessionStorage.removeItem("loginRedirect");

      alert(response.data.message || "로그인에 성공했습니다");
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
      <div className="animate-spin rounded-full h-12 w-12 border-t-2 border-b-2 border-primary mb-4"></div>
      <p className="text-lg font-medium text-primary">
        카카오 계정을 확인하고 있습니다...
      </p>
    </div>
  );
}