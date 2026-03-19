import { useEffect } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { motion } from "motion/react";
import rollcake from "../assets/breads/rollcake.png";

export default function LoginPage() {
    const navigate = useNavigate();
    const [searchParams] = useSearchParams();

    // 1. 환경 변수 로드 (Vite 기준: VITE_ 접두사 필요)
    const KAKAO_CLIENT_ID = import.meta.env.VITE_KAKAO_CLIENT_ID;
    const REDIRECT_URI = import.meta.env.VITE_KAKAO_REDIRECT_URI;

    // 2. 카카오 인증 URL 생성
    // 사용자가 '로그인' 버튼을 누르면 이동하게 될 목적지 주소입니다.
    const KAKAO_AUTH_URL = `https://kauth.kakao.com/oauth/authorize?client_id=${KAKAO_CLIENT_ID}&redirect_uri=${REDIRECT_URI}&response_type=code`;

    useEffect(() => {
        // 이미 서비스 전용 토큰이 있다면 메인으로 리다이렉트
        if (localStorage.getItem("accessToken")) {
            navigate("/", { replace: true });
        }
    }, [navigate]);

    // 3. 카카오 로그인 핸들러
    const handleKakaoLogin = () => {
        // 브라우저의 주소창을 카카오 인증 URL로 변경하여 페이지를 이동시킵니다.
        window.location.href = KAKAO_AUTH_URL;
    };

    return (
        <div className="min-h-screen bg-transparent flex flex-col items-center justify-center px-6 py-12">
            <motion.div
                initial={{ y: -20, opacity: 0 }}
                animate={{ y: 0, opacity: 1 }}
                className="w-full max-w-md flex flex-col items-center text-center mb-10"
            >
                {/* 로고 영역 */}
                <div className="flex items-center gap-2 cursor-pointer" onClick={() => navigate("/")}>
                    <img src={rollcake} alt="로리" className="w-16 h-16 object-contain" />
                    <h1 className="text-4xl font-bold text-primary tracking-tight">EVENOVEN</h1>
                </div>
                <h2 className="text-lg text-primary">오브니와 함께 빵투어를 시작해보세요!</h2>
            </motion.div>

            <motion.div
                initial={{ y: 20, opacity: 0 }}
                animate={{ y: 0, opacity: 1 }}
                transition={{ delay: 0.2 }}
                className="w-full max-w-md space-y-4"
            >
                {/* 버튼 클릭 시 handleKakaoLogin 함수 호출 */}
                <motion.button
                    whileHover={{ scale: 1.02 }}
                    whileTap={{ scale: 0.98 }}
                    onClick={handleKakaoLogin}
                    className="w-full py-4 bg-[#FEE500] text-[#191919] rounded-md font-bold text-lg flex items-center justify-center gap-1 hover:bg-[#FADA0A] transition-all"
                >
                    카카오 로그인
                </motion.button>

                <div className="text-center">
                    <button
                        onClick={() => navigate("/")}
                        className="text-primary/40 text-sm hover:text-primary transition-colors underline underline-offset-4"
                    >
                        로그인 없이 둘러보기
                    </button>
                </div>
            </motion.div>
        </div>
    );
}