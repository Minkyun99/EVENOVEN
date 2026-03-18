import { Link, useNavigate } from "react-router";
// Lucide icons removed
import { motion } from "motion/react";
import { useState, useEffect } from "react";
import { useUserStore } from "../../store/User";
import Header from "../components/Header";

interface RecentBakery {
  id: number;
  name: string;
  visitDate: string;
  rating: number;
}


export default function ProfilePage() {
  const navigate = useNavigate();
  const clearUser = useUserStore((state) => state.clearUser);
  const [isLoggedIn, setIsLoggedIn] = useState(false);
  const [nickname, setNickname] = useState("달달한 단팥빵");
  const [isEditingNickname, setIsEditingNickname] = useState(false);
  const [notifications, setNotifications] = useState(true);

  useEffect(() => {
    const authStatus = localStorage.getItem("isLoggedIn") === "true";
    setIsLoggedIn(authStatus);
  }, []);

  const handleLogout = () => {
    clearUser();
    setIsLoggedIn(false);
    alert("로그아웃 되었습니다.");
    navigate("/login");
  };

  const handleNicknameEdit = () => {
    setIsEditingNickname(true);
  };

  const handleNicknameSave = () => {
    setIsEditingNickname(false);
  };

  if (!isLoggedIn) {
    return (
      <div className="min-h-screen bg-transparent">
        <Header title="내 프로필" />
        <div className="max-w-4xl mx-auto px-4 py-20 flex flex-col items-center text-center">
          <motion.div
            initial={{ scale: 0.8, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            className="mb-8"
          >
            <div className="w-32 h-32 bg-[#fdfaf7] rounded-full flex items-center justify-center border-4 border-primary/20 overflow-hidden mb-6 text-4xl">
              🥐
            </div>
          </motion.div>

          <motion.h2
            initial={{ y: 10, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            transition={{ delay: 0.1 }}
            className="text-2xl font-bold text-gray-800 mb-2"
          >
            로그인이 필요합니다
          </motion.h2>
          <motion.p
            initial={{ y: 10, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            transition={{ delay: 0.2 }}
            className="text-gray-600 mb-10"
          >
            들렌이와 함께하는 빵투어 로그인을 하고<br />
            나만의 빵집 루트를 관리해보세요!
          </motion.p>

          <motion.button
            initial={{ y: 10, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            transition={{ delay: 0.3 }}
            whileHover={{ scale: 1.05 }}
            whileTap={{ scale: 0.95 }}
            onClick={() => navigate("/login")}
            className="px-12 py-4 bg-transparent border-2 border-primary text-primary rounded-2xl font-bold text-lg hover:bg-primary/5 transition-all shadow-none"
          >
            로그인하기
          </motion.button>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-transparent">
      {/* 헤더 */}
      <Header title="내 프로필" />

      <div className="max-w-4xl mx-auto px-4 py-6" style={{ transform: "scale(1)" }}>
        {/* 프로필 카드 */}
        <motion.div
          initial={{ y: -20, opacity: 0 }}
          animate={{ y: 0, opacity: 1 }}
          className="bg-primary/10 rounded-[40px_20px_45px_15px] p-8 border-2 border-primary/20 mb-6 text-primary"
        >
          <div className="flex items-center gap-6 mb-4">
            <motion.div
              whileHover={{ scale: 1.1, rotate: 5 }}
              className="w-20 h-20 bg-[#fdfaf7] border-2 border-primary/20 rounded-full flex items-center justify-center text-4xl cursor-pointer"
            >
              🥐
            </motion.div>

            <div className="flex-1">
              {isEditingNickname ? (
                <div className="flex items-center gap-2">
                  <input
                    type="text"
                    value={nickname}
                    onChange={(e) => setNickname(e.target.value)}
                    className="px-3 py-2 rounded-lg text-gray-800 outline-none"
                    autoFocus
                  />
                  <button
                    onClick={handleNicknameSave}
                    className="px-4 py-2 bg-primary text-white rounded-lg font-bold hover:bg-primary/90 transition-colors"
                  >
                    저장
                  </button>
                </div>
              ) : (
                <div className="flex items-center gap-3">
                  <h2 className="text-2xl font-bold">{nickname}</h2>
                  <button
                    onClick={handleNicknameEdit}
                    className="p-2 hover:bg-primary/20 rounded-full transition-colors font-bold text-primary"
                  >
                    ✎
                  </button>
                </div>
              )}
              <p className="text-amber-800 mt-1">🧭빵집 탐험가</p>
            </div>
          </div>

          <div className="flex justify-center gap-16 mt-6 pt-6 border-t border-primary/20">
            <div className="text-center">
              <div className="text-2xl font-bold">12</div>
              <div className="text-sm text-amber-800">저장한 빵집</div>
            </div>
            <div className="text-center">
              <div className="text-2xl font-bold">8</div>
              <div className="text-sm text-amber-800">작성한 리뷰</div>
            </div>
          </div>
        </motion.div>

        {/* 설정 */}
        <motion.div
          initial={{ y: 20, opacity: 0 }}
          animate={{ y: 0, opacity: 1 }}
          transition={{ delay: 0.2 }}
          className="bg-transparent rounded-[30px_15px_35px_10px] p-6 border-2 border-primary/20"
        >
          <div className="flex items-center gap-2 mb-4">
            <span className="text-xl">⚙️</span>
            <h3 className="font-bold text-primary">설정</h3>
          </div>

          <div className="space-y-4">
            {/* 알림 설정 */}
            <div className="flex items-center justify-between p-4 bg-primary/5 rounded-[15px_25px_10px_20px] border border-primary/10">
              <div className="flex items-center gap-3">
                <span className="text-xl">🔔</span>
                <div>
                  <h4 className="font-bold text-gray-800">알림 설정</h4>
                  <p className="text-sm text-gray-600">새로운 추천을 받아보세요</p>
                </div>
              </div>

              <motion.button
                whileTap={{ scale: 0.95 }}
                onClick={() => setNotifications(!notifications)}
                className={`w-14 h-8 rounded-full transition-colors ${notifications ? "bg-primary/40" : "bg-primary/10"
                  }`}
              >
                <motion.div
                  animate={{ x: notifications ? 24 : 0 }}
                  className="w-6 h-6 bg-white rounded-full mx-1"
                />
              </motion.button>
            </div>

            <motion.button
              whileHover={{ scale: 1.02 }}
              whileTap={{ scale: 0.98 }}
              onClick={handleLogout}
              className="w-full p-4 bg-transparent text-primary/60 rounded-xl font-bold hover:bg-primary/5 transition-colors border-2 border-primary/20"
            >
              로그아웃
            </motion.button>
          </div>
        </motion.div>
      </div>
    </div>
  );
}