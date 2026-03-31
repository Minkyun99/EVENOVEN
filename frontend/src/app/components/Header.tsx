// src/app/pages/Header.tsx

import { Link, useNavigate, useLocation } from "react-router";
import { motion } from "motion/react";
import logo from "../assets/logo.png";

interface HeaderProps {
  title?: string;
  onBack?: () => void;
}

export default function Header({ title, onBack }: HeaderProps) {
  const location = useLocation();
  const navigate = useNavigate();

  // 현재 경로에 따라 기본 타이틀을 설정하는 로직 (선택 사항)
  const displayTitle = title || (location.pathname === "/chat" ? "빵집 루트 추천" : "");

  return (
    <header
      className="bg-white/95 backdrop-blur-sm border-b-2 border-primary/20 sticky top-0 z-50"
      style={{ paddingTop: "env(safe-area-inset-top, 0px)" }}
    >
      <div className="max-w-4xl mx-auto px-4 py-3 flex items-center justify-between">

        {/* 왼쪽 섹션: 뒤로가기 + 타이틀 혹은 로고 */}
        <div className="flex items-center gap-3">
          {location.pathname !== "/" ? (
            <>
              <button
                onClick={onBack ? onBack : () => navigate(-1)}
                className="ml-4 text-2xl transition-colors font-bold text-primary"
              >
                ←

              </button>
              {/* displayTitle이 있을 때만 h1 렌더링 */}
              {displayTitle && (
                <h1 className="text-xl font-bold text-primary">{displayTitle}</h1>
              )}
            </>
          ) : (
            /* 메인 페이지일 때 로고 표시 */
            <div className="flex items-center gap-2">
              <img src={logo} alt="logo" className="w-auto h-12" />
            </div>
          )}
        </div>

        {/* 오른쪽 섹션: 내비게이션 아이콘들 */}
        <div className="flex items-center gap-2">
          <Link to="/search">
            <motion.div
              whileHover={{ scale: 1.1 }}
              whileTap={{ scale: 0.95 }}
              className={`p-2 rounded-full transition-colors flex items-center justify-center ${location.pathname === "/search"
                ? "bg-primary/15 text-primary"
                : "hover:bg-primary/5 text-primary"
                }`}
              title="검색"
            >
              <span className="text-4xl">⌕</span>
            </motion.div>
          </Link>
        </div>
      </div>
    </header >
  );
}
