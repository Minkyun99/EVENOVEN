// src/app/pages/MainPage.tsx

import { Link, useNavigate } from "react-router";
import { motion, AnimatePresence } from "motion/react";
import { useState, useEffect, useRef } from "react";
import Header from "../components/Header";
import RollCakeSearch from "../assets/rollcake_search.png";
import cakePiece from "../assets/cake.png";
import rollcake from "../assets/rollcake.png";

interface Bakery {
  id: number;
  slug: string;
  name: string;
  address: string;
  keywords?: string;
  specialty?: string;
  rating: number;
}

const mockBakeries: Bakery[] = [
  {
    id: 1,
    slug: "sweet-morning-bakery",
    name: "달콤한 아침 베이커리",
    address: "서울시 강남구",
    keywords: "크로와상",
    rating: 4.8,
  },
  {
    id: 2,
    slug: "bbang-bbang-house",
    name: "빵빵터지는집",
    address: "서울시 마포구",
    keywords: "소금빵",
    rating: 4.9,
  },
  {
    id: 3,
    slug: "warm-bakery",
    name: "따끈따끈 베이커리",
    address: "서울시 성동구",
    keywords: "에그타르트",
    rating: 4.7,
  },
  {
    id: 4,
    slug: "cloud-bread-house",
    name: "구름빵집",
    address: "서울시 송파구",
    keywords: "카스테라",
    rating: 4.0,
  },
  {
    id: 5,
    slug: "happy-bakery",
    name: "행복한 빵집",
    address: "서울시 종로구",
    keywords: "단팥빵",
    rating: 4.5,
  },
  {
    id: 7,
    slug: "nyamnyam-bakery",
    name: "냠냠빵집",
    address: "대전시 유성구",
    keywords: "샌드위치",
    rating: 4.7,
  },
];

const getBakeryKeywordText = (bakery: Bakery) => {
  return bakery.keywords || bakery.specialty || "대표 메뉴";
};

export const getBakeryEmoji = (rawKeyword?: string) => {
  const keyword = rawKeyword ?? "";

  if (keyword.includes("크로와상") || keyword.includes("소금빵")) return "🥐";
  if (keyword.includes("식빵")) return "🍞";
  if (keyword.includes("타르트") || keyword.includes("에그타르트")) return "🥧";
  if (keyword.includes("단팥빵")) return "🫓";
  if (keyword.includes("카스테라")) return "🧇";
  if (keyword.includes("샌드위치")) return "🥪";
  return "🥖";
};

export default function MainPage() {
  const navigate = useNavigate();
  const containerRef = useRef<HTMLDivElement>(null);

  const [activeSection, setActiveSection] = useState(0);
  const [randomBakeries, setRandomBakeries] = useState<Bakery[]>([]);
  const [isLoginModalOpen, setIsLoginModalOpen] = useState(false);

  const BAKERY_DETAIL_BASE_URL =
    import.meta.env.VITE_BAKERY_DETAIL_BASE_URL || "http://localhost:3000";

  useEffect(() => {
    const shuffled = [...mockBakeries].sort(() => Math.random() - 0.5);
    setRandomBakeries(shuffled.slice(0, 3));

    const handleScroll = () => {
      if (containerRef.current) {
        const scrollTop = containerRef.current.scrollTop;
        const sectionHeight = window.innerHeight;
        setActiveSection(Math.round(scrollTop / sectionHeight));
      }
    };

    const container = containerRef.current;
    container?.addEventListener("scroll", handleScroll);

    return () => container?.removeEventListener("scroll", handleScroll);
  }, []);

  const handleMapClick = (e: React.MouseEvent) => {
    if (localStorage.getItem("isLoggedIn") !== "true") {
      e.preventDefault();
      setIsLoginModalOpen(true);
    }
  };

  const scrollToSection = (index: number) => {
    containerRef.current?.scrollTo({
      top: index * window.innerHeight,
      behavior: "smooth",
    });
  };

  const buildBakeryDetailUrl = (slug: string, id: number) => {
    const currentPath =
      window.location.pathname +
      window.location.search +
      window.location.hash;

    const normalizedBaseUrl = BAKERY_DETAIL_BASE_URL.replace(/\/$/, "");
    const encodedReturnTo = encodeURIComponent(currentPath);

    return `${normalizedBaseUrl}/bakeries/${slug}/${id}?returnTo=${encodedReturnTo}`;
  };

  const handleBakeryClick = (bakery: Bakery) => {
    window.location.href = buildBakeryDetailUrl(bakery.slug, bakery.id);
  };

  return (
    <div
      ref={containerRef}
      className="h-screen overflow-y-auto snap-y snap-mandatory bg-transparent scroll-smooth no-scrollbar"
      style={{ overscrollBehaviorY: "contain" }}
    >
      <Header />

      <div className="fixed right-4 top-1/8 -translate-y-1/2 z-50 flex flex-col gap-3">
        {[0, 1].map((index) => (
          <button
            key={index}
            onClick={() => scrollToSection(index)}
            className={`w-2.5 h-2.5 rounded-full transition-all duration-500 ${
              activeSection === index
                ? "bg-primary/80 h-5"
                : "bg-primary/20 hover:bg-primary/40"
            }`}
          />
        ))}
      </div>

      <main className="max-w-4xl mx-auto px-4">
        {/* SECTION 1 */}
        <section className="h-screen snap-start flex flex-col justify-center pb-10">
          <motion.div
            initial={{ y: -30, opacity: 0 }}
            whileInView={{ y: 0, opacity: 1 }}
            viewport={{ amount: 0.5 }}
            transition={{ duration: 0.8, ease: "easeOut" }}
            className="text-center mb-15 pt-10"
          >
            <div className="inline-block relative">
              <h1 className="text-4xl font-black text-primary mb-2 tracking-tighter">
                EVENOVEN
              </h1>
              <div className="h-0.5 b-1 bg-primary/20 w-full rounded-full"></div>
              <p className="text-primary/70 mt-2 tracking-widest text-sm italic">
                오브니와 함께 나만의 디저트를 쌓아보세요!
              </p>
            </div>
          </motion.div>

          <div className="space-y-24 relative text-primary">
            <Link to="/chat">
              <motion.div
                initial={{ x: -50, opacity: 0 }}
                whileInView={{ x: 0, opacity: 1 }}
                viewport={{ amount: 0.5 }}
                transition={{
                  duration: 0.7,
                  delay: 0.2,
                  type: "spring",
                  stiffness: 50,
                }}
                whileHover={{ scale: 1.02 }}
                className="flex items-center gap-8 group cursor-pointer"
              >
                <div className="w-40 h-40 shrink-0 relative">
                  <div className="absolute inset-0 bg-stone-200/20 rounded-full blur-2xl group-hover:bg-primary/5 transition-colors" />
                  <div
                    className="w-full h-full relative z-10 drop-shadow-xl group-hover:rotate-6 transition-transform"
                    style={{
                      backgroundImage: `url(${RollCakeSearch})`,
                      backgroundSize: "contain",
                      backgroundRepeat: "no-repeat",
                      backgroundPosition: "center",
                    }}
                  />
                </div>
                <div className="flex-1 border-b-2 border-dotted border-primary/30 pb-4">
                  <div className="flex justify-between items-end mb-1">
                    <h3 className="text-2xl font-bold">빵집 루트 추천받기</h3>
                    <span className="mr-2 text-lg font-black text-primary/40">
                      01
                    </span>
                  </div>
                  <p className="text-primary/70 text-sm italic">
                    오브니가 추천하는 완벽한 빵 투어 코스
                  </p>
                </div>
              </motion.div>
            </Link>

            <Link to="/map" onClick={handleMapClick}>
              <motion.div
                initial={{ x: 50, opacity: 0 }}
                whileInView={{ x: 0, opacity: 1 }}
                viewport={{ amount: 0.5 }}
                transition={{
                  duration: 0.7,
                  delay: 0.4,
                  type: "spring",
                  stiffness: 50,
                }}
                whileHover={{ scale: 1.02 }}
                className="flex flex-row-reverse items-center gap-8 group cursor-pointer text-right mt-10"
              >
                <div className="w-40 h-40 shrink-0 relative">
                  <div className="absolute inset-0 bg-stone-200/20 rounded-full blur-2xl group-hover:bg-primary/5 transition-colors" />
                  <div
                    className="w-full h-full relative z-10 drop-shadow-xl group-hover:-rotate-6 transition-transform"
                    style={{
                      backgroundImage: `url(${cakePiece})`,
                      backgroundSize: "contain",
                      backgroundRepeat: "no-repeat",
                      backgroundPosition: "center",
                    }}
                  />
                </div>
                <div className="flex-1 border-b-2 border-dotted border-primary/30 pb-4">
                  <div className="flex flex-row-reverse justify-between items-end mb-1">
                    <h3 className="text-2xl font-bold">나의 지도</h3>
                    <span className="ml-2 text-lg font-black text-primary/40">
                      02
                    </span>
                  </div>
                  <p className="text-primary/70 text-sm italic">
                    차곡차곡 쌓인 나만의 달콤한 빵집 저장소
                  </p>
                </div>
              </motion.div>
            </Link>
          </div>
        </section>

        {/* SECTION 2 */}
        <section className="h-screen snap-start flex flex-col justify-center py-20">
          <motion.div
            initial={{ y: 80, opacity: 0 }}
            whileInView={{ y: 0, opacity: 1 }}
            viewport={{ amount: 0.3 }}
            transition={{ type: "spring", stiffness: 50, damping: 20 }}
            className="space-y-16 text-primary"
          >
            <div className="text-center mb-10">
              <div className="inline-block relative">
                <h1 className="text-4xl font-black text-primary mb-2 uppercase tracking-tighter">
                  From OVUNI
                </h1>
                <div className="h-0.5 b-1 bg-primary/20 w-full rounded-full"></div>
                <p className="text-primary/70 mt-2 tracking-widest text-sm uppercase">
                  오브니가 키워드를 기반으로 추천해드릴게요!
                </p>
              </div>
            </div>

            <div className="space-y-12">
              {randomBakeries.map((bakery, index) => {
                const keywordText = getBakeryKeywordText(bakery);

                return (
                  <motion.div
                    key={bakery.id}
                    initial={{ x: index % 2 === 0 ? -30 : 30, opacity: 0 }}
                    whileInView={{ x: 0, opacity: 1 }}
                    transition={{ duration: 0.6, delay: 0.1 * index }}
                    onClick={() => handleBakeryClick(bakery)}
                    className={`flex ${
                      index % 2 !== 0 ? "flex-row-reverse text-right" : ""
                    } items-center gap-8 group cursor-pointer px-2`}
                  >
                    <div className="w-24 h-24 shrink-0 relative">
                      <div className="w-full h-full bg-primary/5 rounded-full flex items-center justify-center text-4xl shadow-sm group-hover:scale-110 transition-transform">
                        {getBakeryEmoji(keywordText)}
                      </div>
                    </div>

                    <div className="flex-1 border-b-2 border-dotted border-primary/30 pb-4">
                      <div
                        className={`flex ${
                          index % 2 !== 0 ? "flex-row-reverse" : ""
                        } justify-between items-end mb-1`}
                      >
                        <h3 className="text-xl font-bold">{bakery.name}</h3>
                        <span className="text-lg font-black text-primary/40">
                          {String(index + 1).padStart(2, "0")}
                        </span>
                      </div>
                      <p className="text-primary/70 text-sm italic">
                        {keywordText} · ★ {bakery.rating}
                      </p>
                      <p className="text-primary/50 text-xs mt-1">{bakery.address}</p>
                    </div>
                  </motion.div>
                );
              })}
            </div>
          </motion.div>
        </section>
      </main>

      <AnimatePresence>
        {isLoginModalOpen && (
          <LoginRequiredModal
            isOpen={isLoginModalOpen}
            onClose={() => setIsLoginModalOpen(false)}
          />
        )}
      </AnimatePresence>
    </div>
  );
}

function LoginRequiredModal({
  isOpen,
  onClose,
}: {
  isOpen: boolean;
  onClose: () => void;
}) {
  const navigate = useNavigate();

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center p-4">
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        onClick={onClose}
        className="absolute inset-0 bg-black/60 backdrop-blur-sm"
      />
      <motion.div
        initial={{ scale: 0.9, opacity: 0, y: 20 }}
        animate={{ scale: 1, opacity: 1, y: 0 }}
        exit={{ scale: 0.9, opacity: 0, y: 20 }}
        className="relative bg-white rounded-3xl p-8 max-w-sm w-full text-center"
      >
        <div className="w-16 h-16 bg-primary/10 rounded-full flex items-center justify-center mx-auto mb-4">
          <img src={rollcake} alt="rollcake" />
        </div>
        <h3 className="text-xl font-bold text-primary mb-2">
          로그인이 필요해요
        </h3>
        <p className="text-primary/60 mb-8">
          루트 저장과 지도를 확인하려면
          <br />
          먼저 로그인해주세요!
        </p>
        <div className="flex flex-col gap-3">
          <button
            onClick={() => navigate("/login")}
            className="w-full py-4 border-2 border-primary text-primary rounded-md font-bold shadow-xs hover:bg-primary/10 shadow-primary/20 transition-transform active:scale-95"
          >
            로그인하러 가기
          </button>
          <button
            onClick={onClose}
            className="w-full py-4 border-2 border-primary/50 text-primary/50 rounded-md font-bold shadow-xs hover:bg-primary/10 shadow-primary/10 transition-transform active:scale-95"
          >
            나중에 하기
          </button>
        </div>
      </motion.div>
    </div>
  );
}