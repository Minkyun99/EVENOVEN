import { Link, useNavigate } from "react-router";
import { motion, AnimatePresence } from "motion/react";
import { useEffect, useRef, useMemo } from "react";

import Header from "../components/Header";
import RollCakeSearch from "../assets/breads/rollcake_search.png";
import cakePiece from "../assets/breads/cake.png";
import rollcake from "../assets/breads/rollcake.png";

import { RECOMMEND_ICONS } from "../../utils/recommendAssets";

import { useMainPageStore } from "../../store/MainPage";
import { useSectionScroll } from "../../hooks/useSectionScroll";
import { useBakeryNavigation } from "../../hooks/Navigations";
import { useUserStore } from "../../store/User";
import { fetchUserRecommendation } from "../api/User";
import {
  getBakeryAddress,
  getBakeryEmoji,
  getBakeryKeywordText,
} from "../../utils/bakeries";

export default function MainPage() {
  const navigate = useNavigate();
  const containerRef = useRef<HTMLDivElement>(null);

  const activeSection = useMainPageStore((state) => state.activeSection);
  const setActiveSection = useMainPageStore((state) => state.setActiveSection);

  const randomBakeries = useMainPageStore((state) => state.randomBakeries);
  const setRandomBakeries = useMainPageStore(
    (state) => state.setRandomBakeries
  );

  const isLoginModalOpen = useMainPageStore(
    (state) => state.isLoginModalOpen
  );
  const setIsLoginModalOpen = useMainPageStore(
    (state) => state.setIsLoginModalOpen
  );

  const { navigateToBakery } = useBakeryNavigation();

  const user = useUserStore((state) => state.user);
  const showSection2 = !!user && randomBakeries.length > 0;

  // Create random, stable indices for the 3 recommend images
  const randomImageIndices = useMemo(() => {
    if (RECOMMEND_ICONS.length === 0) return [0, 0, 0];
    return randomBakeries.map(() => Math.floor(Math.random() * RECOMMEND_ICONS.length));
  }, [randomBakeries]);

  useEffect(() => {
    const loadRecommendation = async () => {
      if (user?.userId) {
        try {
          const data = await fetchUserRecommendation(user.userId);
          const bakeries = data?.bakeries || [];
          setRandomBakeries(bakeries);
        } catch (error) {
          console.error("추천 정보를 불러오지 못했습니다:", error);
          setRandomBakeries([]);
        }
      } else {
        setRandomBakeries([]);
      }
    };

    void loadRecommendation();
  }, [user?.userId, setRandomBakeries]);

  useSectionScroll({
    containerRef,
    onSectionChange: setActiveSection,
  });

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

  return (
    <>
      <Header />
      <div
        ref={containerRef}
        className="h-screen overflow-y-auto snap-y snap-mandatory bg-transparent scroll-smooth no-scrollbar"
        style={{ overscrollBehaviorY: "contain" }}
      >

        <div className="fixed right-4 top-24 md:top-28 z-50 flex flex-col gap-3">
          {(showSection2 ? [0, 1] : [0]).map((index) => (
            <button
              key={index}
              onClick={() => scrollToSection(index)}
              className={`w-2.5 h-2.5 rounded-full transition-all duration-500 ${activeSection === index
                ? "bg-primary/80 h-5"
                : "bg-primary/20 hover:bg-primary/40"
                }`}
            />
          ))}
        </div>

        <main className="max-w-4xl mx-auto px-4">
          {/* SECTION 1 */}
          <section className="h-screen snap-start flex flex-col justify-start pt-14">
            <motion.div
              initial={{ y: -30, opacity: 0 }}
              whileInView={{ y: 0, opacity: 1 }}
              viewport={{ amount: 0.5 }}
              transition={{ duration: 0.8, ease: "easeOut" }}
              className="text-center mb-15 pt-10"
            >
              <div className="inline-block relative">
                <h1 className="text-3xl font-black text-primary mb-2 tracking-tighter">
                  EVENOVEN
                </h1>
                <div className="h-0.5 b-1 bg-primary/20 w-full rounded-full"></div>
                <p className="text-primary/70 mt-2 mb-6 tracking-widest text-xs italic">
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
                  <div className="w-32 h-32 shrink-0 relative">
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
                  <div className="flex-1 border-b-2 border-dotted border-primary/30 pb-6">
                    <div className="flex justify-between items-end mb-1">
                      <h3 className="text-lg font-bold">빵집 루트 추천</h3>
                      <span className="mr-2 text-lg font-black text-primary/40">
                        01
                      </span>
                    </div>
                    <p className="text-primary/70 text-[12px]">
                      오브니가 추천하는 빵 코스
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
                  className="flex flex-row-reverse items-center gap-8 group cursor-pointer text-right mt-16"
                >
                  <div className="w-32 h-32 shrink-0 relative">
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
                  <div className="flex-1 border-b-2 border-dotted border-primary/30 pb-6">
                    <div className="flex flex-row-reverse justify-between items-end mb-1">
                      <h3 className="text-lg font-bold">나의 지도</h3>
                      <span className="ml-2 text-lg font-black text-primary/40">
                        02
                      </span>
                    </div>
                    <p className="text-primary/70 text-[12px]">
                      나만의 달콤한 빵집 저장소
                    </p>
                  </div>
                </motion.div>
              </Link>
            </div>
          </section>

          {/* SECTION 2 */}
          {showSection2 && (
            <section className="h-screen snap-start flex flex-col justify-start pt-24">
              <motion.div
                initial={{ y: 80, opacity: 0 }}
                whileInView={{ y: 0, opacity: 1 }}
                viewport={{ amount: 0.3 }}
                transition={{ type: "spring", stiffness: 50, damping: 20 }}
                className="space-y-16 text-primary"
              >
                <div className="text-center mb-15">
                  <div className="inline-block relative">
                    <h1 className="text-3xl font-black text-primary mb-2 uppercase tracking-tighter">
                      From OVUNI
                    </h1>
                    <div className="h-0.5 b-1 bg-primary/20 w-full rounded-full"></div>
                    <p className="text-primary/70 mt-2 mb-2 tracking-widest text-xs uppercase">
                      오브니가 키워드를 기반으로 추천해드릴게요!
                    </p>
                  </div>
                </div>

                <div className="space-y-12">
                  {randomBakeries.map((bakery, index) => {
                    const keywordText = getBakeryKeywordText(bakery);

                    return (
                      <motion.div
                        key={`${bakery.name}-${index}`}
                        initial={{ x: index % 2 === 0 ? -30 : 30, opacity: 0 }}
                        whileInView={{ x: 0, opacity: 1 }}
                        transition={{ duration: 0.6, delay: 0.1 * index }}
                        onClick={() => navigateToBakery(bakery.slug, bakery.id)}
                        className={`flex ${index % 2 !== 0 ? "flex-row-reverse text-right" : ""
                          } items-center gap-8 group cursor-pointer px-2`}
                      >
                        <div className="w-20 h-20 shrink-0 relative group-hover:scale-110 transition-transform">
                          <div
                            className="w-full h-full bg-primary/5 rounded-full shadow-sm overflow-hidden flex items-center justify-center p-2"
                            onClick={(e) => {
                              e.stopPropagation();
                              navigateToBakery(bakery.slug, bakery.id);
                            }}
                          >
                            <img
                              src={RECOMMEND_ICONS[randomImageIndices[index]] || RECOMMEND_ICONS[0]}
                              alt="bakery-icon"
                              className="w-full h-full object-contain"
                            />
                          </div>
                        </div>

                        <div className="flex-1 border-b-2 border-dotted border-primary/30 pb-4">
                          <div
                            className={`flex ${index % 2 !== 0 ? "flex-row-reverse" : ""
                              } justify-between items-end mb-1`}
                          >
                            <h3 className="text-lg font-bold">{bakery.name}</h3>
                            <span className="text-lg font-black text-primary/40">
                              {String(index + 1).padStart(2, "0")}
                            </span>
                          </div>

                          <p className="text-primary/70 text-[12px]">
                            ★ {typeof bakery.rating === "number" ? bakery.rating.toFixed(1) : "0.0"}
                          </p>

                          <p className="text-primary/50 text-[12px] mt-1">
                            {getBakeryAddress(bakery)}
                          </p>
                        </div>
                      </motion.div>
                    );
                  })}
                </div>
              </motion.div>
            </section>
          )}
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
    </>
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
          {/* 로그인 버튼: A버전의 진한 테두리와 그림자, 클릭 애니메이션 적용 */}
          <button
            onClick={() => navigate("/login")}
            className="w-full py-4 border-2 border-primary text-primary rounded-md font-bold shadow-xs hover:bg-primary/10 shadow-primary/20 transition-transform active:scale-95"
          >
            로그인하러 가기
          </button>

          {/* 나중에 하기 버튼: A버전의 연한 테두리와 텍스트 색상, 클릭 애니메이션 적용 */}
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