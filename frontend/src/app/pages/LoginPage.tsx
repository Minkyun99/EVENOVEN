import { useEffect } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { motion } from "motion/react";
import ovuni from "../assets/ovuni.png"
import rollcake from "../assets/rollcake.png"

export default function LoginPage() {
    const navigate = useNavigate();
    const [searchParams] = useSearchParams();
    const redirectPath = searchParams.get("redirect") || "/";

    // 이미 로그인된 경우 리다이렉트
    useEffect(() => {
        if (localStorage.getItem("isLoggedIn") === "true") {
            navigate("/", { replace: true });
        }
    }, [navigate]);

    const handleKakaoLogin = () => {
        localStorage.setItem("isLoggedIn", "true");
        alert("카카오 로그인 성공!");
        navigate(redirectPath, { replace: true });
    };

    return (
        <div className="min-h-screen bg-transparent flex flex-col items-center justify-center px-6 py-12">
            <motion.div
                initial={{ y: -20, opacity: 0 }}
                animate={{ y: 0, opacity: 1 }}
                className="w-full max-w-md flex flex-col items-center text-center mb-10"
            >
                {/* 브랜딩 영역 */}
                <div className="flex items-center gap-2 cursor-pointer" onClick={() => navigate("/")}>
                    <img src={rollcake} alt="로리" className="w-16 h-16 object-contain" />
                    <h1 className="text-4xl font-bold text-primary tracking-tight">EVENOVEN</h1>
                </div>

                <h2 className="text-lg text-primary">
                    오브니와 함께 빵투어를 시작해보세요!
                </h2>
            </motion.div>

            <motion.div
                initial={{ y: 20, opacity: 0 }}
                animate={{ y: 0, opacity: 1 }}
                transition={{ delay: 0.2 }}
                className="w-full max-w-md space-y-4"
            >
                {/* 카카오 로그인 버튼 */}
                <motion.button
                    whileHover={{ scale: 1.02 }}
                    whileTap={{ scale: 0.98 }}
                    onClick={handleKakaoLogin}
                    className="w-full py-4 bg-[#FEE500] text-[#191919] rounded-md font-bold text-lg flex items-center justify-center gap-1 hover:bg-[#FADA0A] transition-all"
                >
                    Kakao Login
                </motion.button>

                {/* 하단 보조 정보 */}
                <div className="text-center">
                    <button
                        onClick={() => navigate("/")}
                        className="text-primary/40 text-sm hover:text-primary transition-colors underline underline-offset-4"
                    >
                        로그인 없이 둘러보기
                    </button>
                </div>
            </motion.div>

            {/* 배경 장식용 효과 */}
            {/* Background decoration removed */}
        </div>
    );
}
