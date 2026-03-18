import { useEffect } from "react";
import { useNavigate } from "react-router";
import axios from "axios";

/** * 백엔드 API 응답 구조 정의 (TSX의 강점인 타입 안정성 확보) 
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

    useEffect(() => {
        // 1. 카카오 리다이렉트 URL에서 ?code= 뒤의 값을 추출합니다.
        const params = new URLSearchParams(window.location.search);
        const code = params.get("code");

        if (code) {
            // 코드가 존재하면 즉시 백엔드 서버에 로그인을 요청합니다.
            sendCodeToBackend(code);
        } else {
            // 코드가 없다면 비정상적인 접근이므로 다시 로그인 페이지로 보냅니다.
            console.error("인가 코드가 존재하지 않습니다.");
            navigate("/login");
        }
    }, [navigate]);

    /** * 백엔드로 인가 코드를 전달하는 비동기 함수 
     */
    const sendCodeToBackend = async (code: string) => {
        try {
            // 2. 백엔드 개발자와 약속한 API 엔드포인트로 POST 요청
            // 요청 본문(Body)에 인가 코드(code)를 실어 보냅니다.
            const response = await axios.post<KakaoLoginResponse>(
                "/api/v1/auth/oauth/kakao",
                { code },
                {
                    // 쿠키 기반의 RefreshToken을 받기 위해 필수적인 설정입니다.
                    withCredentials: true
                }
            );

            // 3. 백엔드에서 성공(200 OK) 응답을 주었을 때
            if (response.status === 200) {
                // 백엔드가 생성해준 서비스 전용 AccessToken을 추출합니다.
                const { accessToken, refreshToken } = response.data.data;

                if (accessToken) {
                    // 4. 로컬 스토리지에 토큰을 저장하여 로그인 상태를 유지합니다.
                    localStorage.setItem("accessToken", accessToken);
                    localStorage.setItem("isLoggedIn", "true");
    
                    // 성공 메시지를 띄우고 메인 페이지로 이동합니다.
                    alert(response.data.message || "로그인에 성공했습니다");
                    navigate("/", { replace: true });
                }
            }
        } catch (error: any) {
            // 에러 발생 시 처리 (예: 인가 코드가 만료되었거나 서버 에러 등)
            console.error("로그인 API 통신 에러:", error);
            alert("로그인 처리 중 문제가 발생했습니다.");
            navigate("/login");
        }
    };

    return (
        // 사용자가 리다이렉트되어 코드를 처리하는 동안 보여줄 로딩 화면
        <div className="min-h-screen flex flex-col items-center justify-center">
            <div className="animate-spin rounded-full h-12 w-12 border-t-2 border-b-2 border-primary mb-4"></div>
            <p className="text-lg font-medium text-primary">카카오 계정을 확인하고 있습니다...</p>
        </div>
    );
}