"use client";

import { useNavigate } from "react-router";
import { motion, AnimatePresence } from "motion/react";
import { useEffect, useMemo } from "react";
import Header from "../components/Header";
import Pagination from "../components/Pagination";

import { RECOMMEND_ICONS } from "../../utils/recommendAssets";
import { useSearchStore } from "../../store/SearchPage";
// 1. 네비게이션용 커스텀 훅 임포트
import { useBakeryNavigation } from "../../hooks/Navigations";

export default function SearchPage() {
  const navigate = useNavigate();
  // 2. 이동 함수 가져오기
  const { navigateToBakery } = useBakeryNavigation();
  const searchQuery = useSearchStore((state) => state.searchQuery);
  const filteredBakeries = useSearchStore((state) => state.filteredBakeries);
  const selectedBakery = useSearchStore((state) => state.selectedBakery);

  const currentPage = useSearchStore((state) => state.currentPage);
  const itemsPerPage = useSearchStore((state) => state.itemsPerPage);
  const serverPage = useSearchStore((state) => state.serverPage);
  const serverTotalPages = useSearchStore((state) => state.serverTotalPages);
  const serverTotalElements = useSearchStore((state) => state.serverTotalElements);
  const hasNext = useSearchStore((state) => state.hasNext);

  const isLoadingBakeries = useSearchStore((state) => state.isLoadingBakeries);

  const setSearchQuery = useSearchStore((state) => state.setSearchQuery);
  const setSelectedBakery = useSearchStore((state) => state.setSelectedBakery);
  const resetSearch = useSearchStore((state) => state.resetSearch);
  const loadBakeries = useSearchStore((state) => state.loadBakeries);
  const handlePageChange = useSearchStore((state) => state.handlePageChange);

  // Create random, stable indices for the 3 recommend images
  const randomImageIndices = useMemo(() => {
    if (RECOMMEND_ICONS.length === 0) return [];
    return filteredBakeries.map(
      (_, index) => index % RECOMMEND_ICONS.length
    );
  }, [filteredBakeries]);

  const getDisplayRating = (bakery: any) => {
    const raw = bakery?.rating ?? bakery?.avgRating ?? bakery?.averageRating;
    const num = Number(raw);
    return Number.isFinite(num) ? num.toFixed(1) : "0.0";
  };

  // 3. 클릭 시 상세 페이지로 이동하는 핸들러 추가
  const handleBakeryClick = (bakery: any) => {
    setSelectedBakery(bakery); // 스토어에 데이터 저장
    // 1. 데이터에 slug가 있는지 확인하고, 없으면 이름을 영어 슬러그 형태로 변환하거나 기본값 부여
    // 보통 상세페이지(Next.js)에서 slug가 검색 키워드로 쓰인다면 이름을 넘겨주는 것이 좋습니다.
    const targetSlug = bakery.slug || bakery.name.replace(/\s+/g, '-').toLowerCase();
    const targetId = bakery.id;

    // 2. 이동 함수 호출
    if (targetId) {
      navigateToBakery(targetSlug, targetId);
    } else {
      console.error("빵집 ID가 없어 이동할 수 없습니다.");
    }
  };

  useEffect(() => {
    const trimmed = searchQuery.trim();

    if (trimmed.length === 0) {
      void loadBakeries("", 0);
      return;
    }

    const timer = setTimeout(() => {
      void loadBakeries(trimmed, 0);
    }, 350);

    return () => clearTimeout(timer);
  }, [searchQuery, loadBakeries]);

  // 페이지 이탈 시 검색 상태 초기화 (sessionStorage 정리 포함)
  useEffect(() => {
    return () => {
      resetSearch();
    };
  }, [resetSearch]);

  const totalPages = useMemo(() => {
    return serverTotalPages > 0 ? serverTotalPages : 1;
  }, [serverTotalPages]);

  const pageWindow = useMemo(() => {
    const groupSize = 5;
    const start = Math.floor((currentPage - 1) / groupSize) * groupSize + 1;
    const end = Math.min(start + groupSize - 1, totalPages);
    const numbers = Array.from({ length: end - start + 1 }, (_, i) => start + i);
    return { start, end, numbers };
  }, [currentPage, totalPages]);

  const currentItems = useMemo(() => {
    return filteredBakeries;
  }, [filteredBakeries]);

  return (
    <div className="min-h-screen bg-transparent pb-20">
      <div className="flex flex-col">
        <Header title="빵집 검색" onBack={() => navigate("/")} />
      </div>

      <div className="max-w-4xl mx-auto px-4 py-6">
        <motion.div
          initial={{ y: -20, opacity: 0 }}
          animate={{ y: 0, opacity: 1 }}
          className="mb-6"
        >
          <div className="relative">
            <div className="relative flex items-center bg-transparent border-2 border-primary/40 rounded-lg shadow-none">
              <span className="absolute left-4 top-1/2 transform -translate-y-1/2 text-3xl text-primary">
                ⌕
              </span>

              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    loadBakeries(searchQuery, 0);
                  }
                }}
                placeholder="지역 또는 빵집 이름을 입력하세요"
                className="flex-1 pl-12 pr-4 py-3 bg-transparent rounded-lg outline-none"
              />

              <motion.button
                whileHover={{ scale: 1.1 }}
                whileTap={{ scale: 0.9 }}
                onClick={resetSearch}
                className="p-3 bg-transparent text-primary/40 rounded-lg hover:text-primary transition-colors"
                type="button"
              >
                <span className="text-xl font-bold mr-2">↺</span>
              </motion.button>
            </div>

          </div>
        </motion.div>

        <div className="flex items-center justify-between mb-4 mt-10">
          <h3 className="font-bold text-primary">
            {searchQuery ? `'${searchQuery}' 검색 결과` : "전체 빵집"}
          </h3>
          <span className="text-xs text-primary">{serverTotalElements} ITEMS</span>
        </div>

        {isLoadingBakeries ? (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            className="text-center py-12"
          >
            <div className="text-4xl mb-4">⌕</div>
            <p className="text-primary">빵집을 검색 중입니다...</p>
          </motion.div>
        ) : filteredBakeries.length === 0 ? (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            className="text-center py-12"
          >
            <div className="text-4xl mb-4">⌕</div>
            <p className="text-primary">검색 결과가 없습니다</p>
          </motion.div>
        ) : (
          <>
            <div className="space-y-6">
              <AnimatePresence mode="wait">
                <motion.div
                  key={currentPage}
                  initial={{ opacity: 0, x: 10 }}
                  animate={{ opacity: 1, x: 0 }}
                  exit={{ opacity: 0, x: -10 }}
                  className="space-y-6"
                >
                  {currentItems.map((bakery, index) => (
                    <motion.div
                      key={bakery.id}
                      initial={{ opacity: 0, y: 10 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ delay: index * 0.05 }}
                      // 4. 클릭 핸들러 변경: 상세 페이지 이동 추가
                      onClick={() => handleBakeryClick(bakery)}
                      className="relative cursor-pointer group"
                    >
                      <div className="flex items-stretch min-h-[120px] drop-shadow-sm group-hover:drop-shadow-lg transition-all">
                        <div
                          className="w-3 shrink-0"
                          style={{
                            backgroundColor: "white",
                            WebkitMaskImage:
                              "radial-gradient(circle at 0 10px, transparent 4px, black 5px)",
                            WebkitMaskSize: "12px 20px",
                            WebkitMaskRepeat: "repeat-y",
                          }}
                        />
                        <div className="flex-1 bg-white px-6 py-4 flex flex-col justify-between">
                          <div className="flex justify-between items-start">
                            <div className="flex gap-4">
                              <div className="w-14 h-14 shrink-0 self-center group-hover:scale-110 transition-transform">
                                <img
                                  src={RECOMMEND_ICONS[randomImageIndices[index]] || RECOMMEND_ICONS[0]}
                                  alt="bakery-icon"
                                  className="w-full h-full object-contain"
                                />
                              </div>
                              <div>
                                <div className="flex items-center gap-2 mb-1">
                                  <h4 className="font-bold text-lg text-primary tracking-tight">
                                    {bakery.name}
                                  </h4>
                                  <span className="text-[10px] px-1.5 py-0.5 border border-primary/30 text-primary/40 font-mono">
                                    NO.{String(index + 1 + serverPage * itemsPerPage).padStart(4, "0")}
                                  </span>
                                </div>
                                <p className="text-xs text-primary/60 flex items-center gap-1">
                                  {bakery.roadAddress}
                                </p>
                                <p className="text-xs text-primary/50 mt-1">
                                  {bakery.district} · {bakery.category}
                                </p>
                              </div>
                            </div>
                            <div className="text-right">
                              <div className="text-primary text-md">
                                ★ {getDisplayRating(bakery)}
                              </div>
                            </div>
                          </div>

                          <div className="mt-4 pt-3 border-t-2 border-dashed border-primary/20 flex items-center justify-between">
                            <span className="text-xs text-primary uppercase tracking-wider">
                              [{bakery.category}]
                            </span>
                          </div>
                        </div>
                        <div
                          className="w-3 shrink-0"
                          style={{
                            backgroundColor: "white",
                            WebkitMaskImage:
                              "radial-gradient(circle at 12px 10px, transparent 4px, black 5px)",
                            WebkitMaskSize: "12px 20px",
                            WebkitMaskRepeat: "repeat-y",
                          }}
                        />
                      </div>
                    </motion.div>
                  ))}
                </motion.div>
              </AnimatePresence>
            </div>

            <Pagination
              currentPage={currentPage}
              totalPages={totalPages}
              hasNext={hasNext}
              onPageChange={handlePageChange}
            />
          </>
        )}
      </div>
    </div>
  );
}

