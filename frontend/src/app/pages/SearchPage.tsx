// src/app/pages/SearchPage.tsx

import { useNavigate } from "react-router";
import { motion, AnimatePresence } from "motion/react";
import { useState, useMemo } from "react";
import Header from "../components/Header";
import BakeryDetailModal from "../components/BakeryDetailModal";
import { getBakeryEmoji } from "./MainPage";

interface Bakery {
  id: number;
  name: string;
  address: string;
  specialty: string;
  rating: number;
  tags: string[];
}

const allBakeries: Bakery[] = [
  { id: 1, name: "달콤한 아침 베이커리", address: "서울시 강남구 테헤란로 123", specialty: "크로와상", rating: 4.8, tags: ["크로와상", "바삭한", "고소한"] },
  { id: 2, name: "빵빵터지는집", address: "서울시 마포구 홍대입구 456", specialty: "소금빵", rating: 4.9, tags: ["소금빵", "바삭한", "담백한"] },
  { id: 3, name: "따끈따끈 베이커리", address: "서울시 성동구 성수동 789", specialty: "에그타르트", rating: 4.7, tags: ["에그타르트", "달콤한"] },
  { id: 4, name: "구름빵집", address: "서울시 송파구 잠실 321", specialty: "카스테라", rating: 4.6, tags: ["카스테라", "부드러운", "달콤한"] },
  { id: 5, name: "행복한 빵집", address: "서울시 종로구 광화문 654", specialty: "단팥빵", rating: 4.5, tags: ["단팥빵", "전통", "달콤한"] },
  { id: 6, name: "빵순이의 꿈", address: "대전시 서구 둔산동 111", specialty: "바게트", rating: 4.7, tags: ["바게트", "바삭한", "고소한"] },
  { id: 7, name: "황금 크러스트", address: "부산시 해운대구 마린시티 222", specialty: "식빵", rating: 4.8, tags: ["식빵", "부드러운", "담백한"] },
  { id: 8, name: "모닝 베이커리", address: "인천시 남동구 구월동 333", specialty: "크림빵", rating: 4.6, tags: ["크림빵", "달콤한", "부드러운"] },
];

export default function SearchPage() {
  const navigate = useNavigate();
  const [searchQuery, setSearchQuery] = useState("");
  const [filteredBakeries, setFilteredBakeries] = useState<Bakery[]>(allBakeries);
  const [selectedBakery, setSelectedBakery] = useState<Bakery | null>(null);

  // 페이지네이션 상태
  const [currentPage, setCurrentPage] = useState(1);
  const itemsPerPage = 5;

  const handleSearch = (query?: string) => {
    const currentQuery = query !== undefined ? query : searchQuery;
    setSearchQuery(currentQuery);
    setCurrentPage(1); // 검색 시 1페이지로 리셋

    if (!currentQuery.trim()) {
      setFilteredBakeries(allBakeries);
      return;
    }

    const filtered = allBakeries.filter(bakery =>
      bakery.name.toLowerCase().includes(currentQuery.toLowerCase()) ||
      bakery.address.toLowerCase().includes(currentQuery.toLowerCase()) ||
      bakery.specialty.toLowerCase().includes(currentQuery.toLowerCase()) ||
      bakery.tags.some(tag => tag.toLowerCase().includes(currentQuery.toLowerCase()))
    );

    setFilteredBakeries(filtered);
  };

  // 현재 페이지에 보여줄 데이터 계산
  const currentItems = useMemo(() => {
    const indexOfLastItem = currentPage * itemsPerPage;
    const indexOfFirstItem = indexOfLastItem - itemsPerPage;
    return filteredBakeries.slice(indexOfFirstItem, indexOfLastItem);
  }, [filteredBakeries, currentPage]);

  const totalPages = Math.ceil(filteredBakeries.length / itemsPerPage);

  return (
    <div className="min-h-screen bg-transparent pb-20">

      <BakeryDetailModal
        isOpen={!!selectedBakery}
        bakery={selectedBakery}
        onClose={() => setSelectedBakery(null)}
      />

      <Header title="빵집 검색" onBack={() => navigate("/")} />

      <div className="max-w-4xl mx-auto px-4 py-6">
        {/* 검색 바 */}
        <motion.div
          initial={{ y: -20, opacity: 0 }}
          animate={{ y: 0, opacity: 1 }}
          className="mb-6"
        >
          <div className="relative flex items-center bg-transparent border-2 border-primary/40 rounded-lg shadow-none">
            <span className="absolute left-4 top-1/2 transform -translate-y-1/2 text-3xl text-primary">⌕</span>
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => handleSearch(e.target.value)}
              onKeyPress={(e) => e.key === "Enter" && handleSearch()}
              placeholder="빵집 이름, 지역, 빵 종류로 검색해보세요"
              className="flex-1 pl-12 pr-4 py-3 bg-transparent rounded-lg outline-none"
            />
            <motion.button
              whileHover={{ scale: 1.1 }}
              whileTap={{ scale: 0.9 }}
              onClick={() => {
                setSearchQuery("");
                setFilteredBakeries(allBakeries);
                setCurrentPage(1);
              }}
              className="p-3 bg-transparent text-primary/40 rounded-lg hover:text-primary transition-colors"
            >
              <span className="text-xl font-bold mr-2">↺</span>
            </motion.button>
          </div>
        </motion.div>

        {/* 결과 요약 */}
        <div className="flex items-center justify-between mb-4 mt-10">
          <h3 className="font-bold text-primary">
            {searchQuery ? `'${searchQuery}' 검색 결과` : "전체 빵집"}
          </h3>
          <span className="text-xs text-primary">{filteredBakeries.length} ITEMS</span>
        </div>

        {/* 리스트 및 페이지네이션 */}
        {filteredBakeries.length === 0 ? (
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="text-center py-12">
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
                      onClick={() => setSelectedBakery(bakery)}
                      className="relative cursor-pointer group"
                    >
                      <div className="flex items-stretch min-h-[120px] drop-shadow-sm group-hover:drop-shadow-lg transition-all">
                        {/* 왼쪽 지그재그 */}
                        <div
                          className="w-3 shrink-0"
                          style={{
                            backgroundColor: 'white',
                            WebkitMaskImage: 'radial-gradient(circle at 0 10px, transparent 4px, black 5px)',
                            WebkitMaskSize: '12px 20px',
                            WebkitMaskRepeat: 'repeat-y'
                          }}
                        />

                        {/* 영수증 본체 */}
                        <div className="flex-1 bg-white px-6 py-4 flex flex-col justify-between">
                          <div className="flex justify-between items-start">
                            <div className="flex gap-4">
                              <div className="text-4xl self-center group-hover:scale-110 transition-transform">
                                {getBakeryEmoji(bakery.specialty)}
                              </div>
                              <div>
                                <div className="flex items-center gap-2 mb-1">
                                  <h4 className="font-bold text-lg text-primary tracking-tight">
                                    {bakery.name}
                                  </h4>
                                  <span className="text-[10px] px-1.5 py-0.5 border border-primary/30 text-primary/40 font-mono">
                                    NO.{bakery.id.toString().padStart(4, '0')}
                                  </span>
                                </div>
                                <p className="text-xs text-primary/60 flex items-center gap-1">
                                  {bakery.address}
                                </p>
                              </div>
                            </div>
                            <div className="text-right">
                              <div className="text-primary text-lg">
                                ★ {bakery.rating.toFixed(1)}
                              </div>
                            </div>
                          </div>

                          <div className="mt-4 pt-3 border-t-2 border-dashed border-primary/20 flex items-center justify-between">
                            <span className="text-xs text-primary uppercase tracking-wider">
                              [{bakery.specialty}]
                            </span>
                          </div>
                        </div>

                        {/* 오른쪽 지그재그 */}
                        <div
                          className="w-3 shrink-0"
                          style={{
                            backgroundColor: 'white',
                            WebkitMaskImage: 'radial-gradient(circle at 12px 10px, transparent 4px, black 5px)',
                            WebkitMaskSize: '12px 20px',
                            WebkitMaskRepeat: 'repeat-y'
                          }}
                        />
                      </div>
                    </motion.div>
                  ))}
                </motion.div>
              </AnimatePresence>
            </div>

            {/* 페이지네이션 UI */}
            {totalPages > 1 && (
              <div className="flex items-center justify-center gap-2 py-8">
                <button
                  onClick={() => setCurrentPage(prev => Math.max(prev - 1, 1))}
                  disabled={currentPage === 1}
                  className="w-8 h-8 rounded-lg border-2 border-primary/20 text-primary/40 hover:border-primary/80 hover:text-primary/80 disabled:opacity-20 transition-all text-sm font-bold"
                >‹</button>
                {Array.from({ length: totalPages }, (_, i) => i + 1).map(page => (
                  <button
                    key={page}
                    onClick={() => setCurrentPage(page)}
                    className={`w-8 h-8 rounded-lg border-2 text-sm font-bold transition-all ${currentPage === page
                      ? "border-primary/80 bg-primary/80 text-white"
                      : "border-primary/40 text-primary/40 hover:border-primary/80 hover:text-primary/80"
                      }`}
                  >{page}</button>
                ))}
                <button
                  onClick={() => setCurrentPage(prev => Math.min(prev + 1, totalPages))}
                  disabled={currentPage === totalPages}
                  className="w-8 h-8 rounded-lg border-2 border-primary/20 text-primary/40 hover:border-primary/80 hover:text-primary disabled:opacity-20 transition-all text-sm font-bold"
                >›</button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}