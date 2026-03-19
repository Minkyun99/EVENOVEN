// src/app/pages/ChatPage.tsx

import { useNavigate } from "react-router";
import { motion, AnimatePresence } from "motion/react";
import { useRef, useEffect } from "react";
import Header from "../components/Header";
import cake from "../assets/cake.png";
import pretzel from "../assets/pretzel.png";
import RollCake from "../assets/rollcake.png";
import bus from "../assets/bus.png";
import calender from "../assets/calender.png";
import heart from "../assets/heart.png";
import region from "../assets/region.png";

import { useChatStore } from "../../store/Chat";
import { useUserStore } from "../../store/User";
import { useUIStore } from "../../store/UI";

import { createSession, refreshSession } from "../api/session";
import { fetchMe } from "../api/Auth";
import {
  fetchChatHistory,
  sendChatMessage,
  parseChatResponse,
} from "../api/Chat";

import type {
  ChatMemory,
  Message,
  ChatKeywords,
  SendChatMessageRequest,
} from "../types/Chat";
import type { UserInfo } from "../types/Auth";

import { saveRoute } from "../api/Route";
import { buildBakeryDetailUrl } from "../../utils/bakeries";

export default function ChatPage() {
  const navigate = useNavigate();

  const BAKERY_DETAIL_BASE_URL =
    import.meta.env.VITE_BAKERY_DETAIL_BASE_URL || "http://localhost:3000";

  // chat store
  const sessionId = useChatStore((state) => state.sessionId);
  const setSessionId = useChatStore((state) => state.setSessionId);

  const messages = useChatStore((state) => state.messages);
  const setMessages = useChatStore((state) => state.setMessages);
  const addMessage = useChatStore((state) => state.addMessage);
  const markMessageSaved = useChatStore((state) => state.markMessageSaved);

  const inputValue = useChatStore((state) => state.inputValue);
  const setInputValue = useChatStore((state) => state.setInputValue);

  const isLoading = useChatStore((state) => state.isLoading);
  const setIsLoading = useChatStore((state) => state.setIsLoading);

  const searchKeywords = useChatStore((state) => state.searchKeywords);
  const setSearchKeywords = useChatStore((state) => state.setSearchKeywords);

  // user store
  const user = useUserStore((state) => state.user);
  const setUser = useUserStore((state) => state.setUser);
  const isAuthLoading = useUserStore((state) => state.isAuthLoading);
  const setIsAuthLoading = useUserStore((state) => state.setIsAuthLoading);

  // ui store
  const isModalOpen = useUIStore((state) => state.isModalOpen);
  const setIsModalOpen = useUIStore((state) => state.setIsModalOpen);

  const isLoginModalOpen = useUIStore((state) => state.isLoginModalOpen);
  const setIsLoginModalOpen = useUIStore((state) => state.setIsLoginModalOpen);

  const routeName = useUIStore((state) => state.routeName);
  const setRouteName = useUIStore((state) => state.setRouteName);

  const savingMessageId = useUIStore((state) => state.savingMessageId);
  const setSavingMessageId = useUIStore((state) => state.setSavingMessageId);

  const isDistrictDropdownOpen = useUIStore(
    (state) => state.isDistrictDropdownOpen
  );
  const setIsDistrictDropdownOpen = useUIStore(
    (state) => state.setIsDistrictDropdownOpen
  );

  const activeMenu = useUIStore((state) => state.activeMenu);
  const setActiveMenu = useUIStore((state) => state.setActiveMenu);

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  const buildDefaultKeywords = (): ChatKeywords => {
    return {
      region: searchKeywords?.region || "서울",
      district: searchKeywords?.district || "중구",
      startDate:
        searchKeywords?.startDate || new Date().toISOString().split("T")[0],
      endDate:
        searchKeywords?.endDate ||
        new Date(Date.now() + 86400000).toISOString().split("T")[0],
      keywords: searchKeywords?.keywords || [],
      transport: searchKeywords?.transport || "대중교통",
    };
  };

  const getRecommendationDetailUrl = (bakery: any, index: number) => {
    const safeBakery = {
      id: bakery?.id ?? index + 1,
      name: bakery?.name ?? "bakery",
      slug_en:
        bakery?.slug ??
        bakery?.slug_en ??
        encodeURIComponent(bakery?.name ?? `bakery-${index + 1}`),
    };

    return buildBakeryDetailUrl(BAKERY_DETAIL_BASE_URL, safeBakery, index);
  };

  // 세션 생성 또는 복원
  useEffect(() => {
    const getSession = async () => {
      try {
        const existingSessionId = localStorage.getItem("session_id");
        if (existingSessionId) {
          setSessionId(existingSessionId);
          return;
        }

        const nextSessionId = await createSession();
        localStorage.setItem("session_id", nextSessionId);
        setSessionId(nextSessionId);
      } catch (error) {
        console.error("세션 생성 실패:", error);
      }
    };

    getSession();
  }, [setSessionId]);

  // 사용자 조회
  useEffect(() => {
    const checkAuth = async () => {
      try {
        setIsAuthLoading(true);
        const data: UserInfo | null = await fetchMe();
        setUser(data);
      } catch (error) {
        console.error("사용자 정보 조회 실패:", error);
        setUser(null);
      } finally {
        setIsAuthLoading(false);
      }
    };

    checkAuth();
  }, [setIsAuthLoading, setUser]);

  // URL 키워드 반영
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const keywordsParam = params.get("keywords");

    if (!keywordsParam) return;

    try {
      const keywords: ChatKeywords = JSON.parse(
        decodeURIComponent(keywordsParam)
      );
      setSearchKeywords(keywords);
    } catch (error) {
      console.error("키워드 파싱 실패:", error);
    }
  }, [setSearchKeywords]);

  // 채팅 기록 조회
  useEffect(() => {
    const loadChatHistory = async () => {
      if (!sessionId) return;

      try {
        setIsLoading(true);

        const sessionsId = localStorage.getItem("session_id") || sessionId;
        const data: ChatMemory[] = await fetchChatHistory(sessionsId);

        if (Array.isArray(data) && data.length > 0) {
          const historyMessages: Message[] = data.map((chat) => ({
            id: chat.id,
            session_id: sessionId || undefined,
            text: chat.content,
            role: chat.role,
            timestamp: new Date(),
          }));
          setMessages(historyMessages);
        } else {
          const initialMessage: Message = {
            id: Date.now(),
            session_id: sessionId || undefined,
            text: "안녕하세요, 저는 오브니에요•‿•",
            role: "bot",
            timestamp: new Date(),
          };
          setMessages([initialMessage]);
        }
      } catch (error) {
        console.error("채팅 기록 조회 실패:", error);

        if (messages.length === 0) {
          const initialMessage: Message = {
            id: Date.now(),
            session_id: sessionId || undefined,
            text: "안녕하세요, 저는 오브니에요•‿•",
            role: "bot",
            timestamp: new Date(),
          };
          setMessages([initialMessage]);
        }
      } finally {
        setIsLoading(false);
      }
    };

    loadChatHistory();
  }, [sessionId, setIsLoading, setMessages, messages.length]);

  // 메시지 변경 시 하단 스크롤
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isLoading]);

  // 메뉴 활성화 시 스크롤
  useEffect(() => {
    if (!activeMenu) return;

    const timer = setTimeout(() => {
      menuRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
    }, 100);

    return () => clearTimeout(timer);
  }, [activeMenu]);

  const handleKeywordToggle = (keyword: string) => {
    setSearchKeywords((prev) => {
      const base: ChatKeywords = prev ?? {
        keywords: [],
        region: undefined,
        district: undefined,
        startDate: undefined,
        endDate: undefined,
        transport: undefined,
      };

      const current = base.keywords || [];

      return {
        ...base,
        keywords: current.includes(keyword)
          ? current.filter((k) => k !== keyword)
          : [...current, keyword],
      };
    });
  };

  const handleSendMessage = async (textOverride?: string) => {
    const messageText = textOverride || inputValue;
    let currentSessionId = localStorage.getItem("session_id") || sessionId;

    if (!messageText.trim()) return;

    if (!currentSessionId) {
      console.error("session_id가 없습니다.");
      return;
    }

    const finalKeywords = buildDefaultKeywords();
    setSearchKeywords(finalKeywords);

    const userMessage: Message = {
      id: Date.now(),
      session_id: currentSessionId || undefined,
      text: messageText,
      role: "user",
      timestamp: new Date(),
    };

    addMessage(userMessage);

    if (!textOverride) {
      setInputValue("");
    }

    try {
      setIsLoading(true);

      const payload: SendChatMessageRequest = {
        content: userMessage.text,
        role: userMessage.role,
        keywords: finalKeywords,
        timestamp: new Date(),
      };

      let response = await sendChatMessage(currentSessionId, payload);

      if (response.status === 401) {
        const newSessionId = await refreshSession();
        localStorage.setItem("session_id", newSessionId);
        setSessionId(newSessionId);
        currentSessionId = newSessionId;

        response = await sendChatMessage(currentSessionId, payload);
      }

      const data = await parseChatResponse(response);

      const botMessage: Message = {
        id: Date.now() + 1,
        session_id: currentSessionId || undefined,
        text: data?.content ?? data?.message ?? "응답이 없습니다.",
        role: "bot",
        timestamp: new Date(),
        recommendations: Array.isArray(data?.recommendations)
          ? data.recommendations
          : undefined,
        isSaved: false,
      };

      addMessage(botMessage);
    } catch (error) {
      console.error(error);

      const errorMessage: Message = {
        id: Date.now() + 2,
        session_id: currentSessionId || undefined,
        text: "메시지 전송 중 오류가 발생했어요. 다시 시도해주세요.",
        role: "bot",
        timestamp: new Date(),
      };

      addMessage(errorMessage);
    } finally {
      setIsLoading(false);
    }
  };

  const handleSaveRoute = async (messageId: number) => {
    if (!user) {
      setIsLoginModalOpen(true);
      return;
    }

    if (!searchKeywords) return;

    setSavingMessageId(messageId);
    setRouteName(
      `${searchKeywords.region || "서울"} ${
        searchKeywords.district || ""
      } 빵집 투어`
    );
    setIsModalOpen(true);
  };

  const confirmSaveRoute = async () => {
    const targetMessage = messages.find((m) => m.id === savingMessageId);
    if (!targetMessage || !targetMessage.recommendations) return;

    const payload = {
      title:
        routeName ||
        `${searchKeywords?.region || "서울"} ${
          searchKeywords?.district || ""
        } 빵집 투어`,
      description: `챗봇이 추천해준 ${
        searchKeywords?.keywords?.join(", ") || "맛있는"
      } 빵집 루트입니다.`,
      bakeries: targetMessage.recommendations,
    };

    try {
      await saveRoute(payload);

      if (savingMessageId !== null) {
        markMessageSaved(savingMessageId);
      }

      setSavingMessageId(null);
      setIsModalOpen(false);

      const responseMessage: Message = {
        id: Date.now(),
        session_id: sessionId || undefined,
        text: `'${payload.title}'를 '나의 지도'에 저장했습니다!\n추가로 궁금한 점이 있거나 새로운 추천을 원하시면 말씀해주세요!`,
        role: "bot",
        timestamp: new Date(),
      };

      addMessage(responseMessage);
    } catch (error) {
      console.error("루트 저장 실패:", error);
      alert("루트 저장 중 오류가 발생했습니다.");
    }
  };

  const menuItems = [
    {
      id: "region",
      label: "여행 장소",
      icon: (
        <img
          src={region}
          alt="region"
          style={{ width: "24px", height: "24px" }}
        />
      ),
    },
    {
      id: "date",
      label: "여행 일자",
      icon: (
        <img
          src={calender}
          alt="calender"
          style={{ width: "24px", height: "24px" }}
        />
      ),
    },
    {
      id: "keywords",
      label: "추천 키워드",
      icon: (
        <img
          src={heart}
          alt="heart"
          style={{ width: "24px", height: "24px" }}
        />
      ),
    },
    {
      id: "transport",
      label: "이동 수단",
      icon: (
        <img src={bus} alt="bus" style={{ width: "24px", height: "24px" }} />
      ),
    },
  ];

  const districts: { [key: string]: string[] } = {
    서울: [
      "강남구",
      "강동구",
      "강북구",
      "강서구",
      "관악구",
      "광진구",
      "구로구",
      "금천구",
      "노원구",
      "도봉구",
      "동대문구",
      "동작구",
      "마포구",
      "서대문구",
      "서초구",
      "성동구",
      "성북구",
      "송파구",
      "양천구",
      "영등포구",
      "용산구",
      "은평구",
      "종로구",
      "중구",
      "중랑구",
    ],
    경기: [
      "수원시",
      "용인시",
      "성남시",
      "고양시",
      "화성시",
      "부천시",
      "남양주시",
      "안산시",
      "안양시",
      "평택시",
      "의정부시",
      "시흥시",
      "파주시",
      "김포시",
      "광명시",
      "군포시",
      "하남시",
      "오산시",
      "이천시",
      "안성시",
      "양주시",
      "포천시",
      "의왕시",
      "여주시",
      "동두천시",
      "과천시",
      "가평군",
      "양평군",
      "연천군",
    ],
    대전: ["대덕구", "동구", "서구", "유성구", "중구"],
    인천: [
      "강화군",
      "계양구",
      "남동구",
      "동구",
      "미추홀구",
      "부평구",
      "서구",
      "연수구",
      "옹진군",
      "중구",
    ],
    대구: ["남구", "달서구", "달성군", "동구", "북구", "서구", "수성구", "중구"],
    부산: [
      "강서구",
      "금정구",
      "기장군",
      "남구",
      "동구",
      "동래구",
      "부산진구",
      "북구",
      "사상구",
      "사하구",
      "서구",
      "수영구",
      "연제구",
      "영도구",
      "중구",
      "해운대구",
    ],
    광주: ["광산구", "남구", "동구", "북구", "서구"],
    제주: [
      "한경면",
      "한림읍",
      "애월읍",
      "제주시",
      "조천읍",
      "구좌읍",
      "대정읍",
      "안덕면",
      "서귀포시",
      "남원읍",
      "표선면",
      "성산읍",
    ],
  };

  if (isAuthLoading) {
    return (
      <div className="h-screen flex items-center justify-center">
        사용자 정보를 확인하는 중...
      </div>
    );
  }

  return (
    <div className="h-screen bg-transparent flex flex-col overflow-hidden">
      <Header title="루트 추천" />

      <div className="flex-1 overflow-y-auto max-w-4xl w-full mx-auto px-4 py-6 no-scrollbar">
        <div className="space-y-4">
          {messages.map((message) => (
            <motion.div
              key={message.id}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              className={`flex ${
                message.role === "bot" ? "justify-start" : "justify-end"
              }`}
            >
              <div
                className={`flex items-end gap-2 w-full ${
                  message.role === "bot" ? "" : "flex-row-reverse"
                }`}
              >
                {message.role === "bot" && (
                  <div className="w-8 h-8 bg-white rounded-xl flex items-center justify-center overflow-hidden shrink-0 border border-primary/50 self-start mt-2">
                    <img
                      src={RollCake}
                      alt="챗봇"
                      className="w-full h-full object-contain"
                    />
                  </div>
                )}

                <div
                  className={`flex flex-col gap-3 max-w-[85%] ${
                    message.role === "bot" ? "items-start" : "items-end"
                  }`}
                >
                  <div
                    className={`px-4 py-1.5 border-2 inline-block ${
                      message.role === "bot"
                        ? "bg-white border-primary/20 text-primary rounded-lg shadow-xs"
                        : "bg-white border-primary text-primary rounded-lg shadow-xs"
                    }`}
                  >
                    <p className="text-primary whitespace-pre-wrap word-break text-sm">
                      {message.text}
                    </p>
                  </div>

                  {message.recommendations && (
                    <motion.div
                      initial={{ opacity: 0, scale: 0.9 }}
                      animate={{ opacity: 1, scale: 1 }}
                      className="relative w-full max-w-[320px] drop-shadow-sm mt-2"
                    >
                      <div
                        className="w-full h-2"
                        style={{
                          backgroundImage:
                            "radial-gradient(circle at 10px 0, transparent 4px, white 5px)",
                          backgroundSize: "20px 10px",
                          backgroundRepeat: "repeat-x",
                        }}
                      />

                      <div className="bg-white px-5 py-2 relative z-10 w-full">
                        <div className="flex justify-between items-center mb-3 mt-1">
                          <div className="border border-gray-800 rounded-full py-0.5 px-2 mr-5 inline-block bg-primary text-[#fdfaf7]">
                            <h3 className="font-bold text-[10px] tracking-wider font-mono uppercase">
                              OVUNI'S PICK
                            </h3>
                          </div>
                          <p className="text-primary text-[10px] font-mono tracking-widest">
                            {new Date().toLocaleDateString()}
                          </p>
                        </div>

                        <div className="bg-black/3 h-28 mb-4 flex items-center justify-center border-2 border-dashed border-primary/40 group relative overflow-hidden transition-colors hover:bg-black/5 cursor-pointer">
                          <div className="text-center opacity-70 flex flex-col items-center">
                            <p className="text-primary text-[10px] tracking-tight">
                              &lt;지도가 여기에 표시됩니다&gt;
                            </p>
                          </div>
                          <div className="absolute inset-0 bg-black/40 flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity z-20">
                            <span className="text-white text-[10px] px-3 py-1 border border-white rounded-full">
                              지도로 크게 보기
                            </span>
                          </div>
                        </div>

                        <div className="space-y-3 relative border-b-2 border-dashed border-primary/30 pb-3 mb-3">
                          {message.recommendations.map(
                            (bakery: any, index: number) => (
                              <a
                                key={bakery.id ?? index}
                                href={getRecommendationDetailUrl(
                                  bakery,
                                  index
                                )}
                                className="flex flex-col gap-1 cursor-pointer hover:bg-black/5 p-1.5 -mx-1.5 rounded-full transition-colors group/item relative z-20"
                              >
                                <div className="flex justify-between items-start">
                                  <h4 className="text-xs font-bold text-primary line-clamp-1 w-[75%]">
                                    {bakery.name}
                                  </h4>
                                  <span className="text-[10px] text-primary w-[25%] text-right font-mono">
                                    ★ {bakery.rating}
                                  </span>
                                </div>
                              </a>
                            )
                          )}
                        </div>

                        <div className="flex justify-center mb-4 mt-4">
                          <motion.button
                            whileHover={!message.isSaved ? { scale: 1.02 } : {}}
                            whileTap={!message.isSaved ? { scale: 0.98 } : {}}
                            onClick={
                              !message.isSaved
                                ? () => handleSaveRoute(message.id)
                                : undefined
                            }
                            disabled={message.isSaved}
                            className={`w-full py-2.5 rounded-none font-bold transition-all border-2 border-primary text-[10px] font-mono tracking-widest flex items-center justify-center gap-2 ${
                              message.isSaved
                                ? "bg-black/5 text-primary cursor-default border-dashed"
                                : "bg-transparent text-primary hover:bg-black/5 uppercase"
                            }`}
                          >
                            {message.isSaved ? "ROUTE KEPT" : "KEEP THIS ROUTE"}
                          </motion.button>
                        </div>
                      </div>

                      <div
                        className="w-full h-2"
                        style={{
                          backgroundImage:
                            "radial-gradient(circle at 10px 8px, transparent 4px, white 5px)",
                          backgroundSize: "20px 10px",
                          backgroundRepeat: "repeat-x",
                        }}
                      />
                    </motion.div>
                  )}
                </div>
              </div>
            </motion.div>
          ))}

          {isLoading && (
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              className="flex justify-center py-6"
            >
              <div className="relative w-full max-w-sm">
                <div className="absolute bottom-0 w-full h-0.5 bg-primary/40 rounded-full" />
                <motion.div
                  animate={{ x: [-30, 200] }}
                  transition={{ duration: 2, repeat: Infinity, ease: "linear" }}
                  className="relative"
                >
                  <motion.div
                    animate={{ rotate: [0, 2, 0, -2, 0], y: [0, -2, 0, -2, 0] }}
                    transition={{
                      duration: 0.5,
                      repeat: Infinity,
                      ease: "easeInOut",
                    }}
                  >
                    <img
                      src={pretzel}
                      alt="pretzel"
                      style={{ width: "60px", height: "60px" }}
                    />
                  </motion.div>
                </motion.div>
                <div className="text-center text-primary text-xs mt-2 font-medium">
                  루트를 추천 중이에요
                </div>
              </div>
            </motion.div>
          )}

          <div ref={messagesEndRef} />
        </div>
      </div>

      <div className="max-w-4xl w-full mx-auto px-3 pb-4">
        <div className="grid grid-cols-2 gap-0.5 rounded-md overflow-hidden border-2 border-primary/70">
          {menuItems.map((item) => (
            <motion.button
              key={item.id}
              whileTap={{ scale: 0.98 }}
              onClick={() =>
                setActiveMenu(activeMenu === item.id ? null : item.id)
              }
              className={`flex flex-col items-center justify-center p-4 transition-colors ${
                activeMenu === item.id ? "bg-primary/90" : "bg-primary/70"
              } text-white`}
            >
              <span className="text-2xl mb-1">{item.icon}</span>
              <span className="text-xs font-normal">{item.label}</span>
            </motion.button>
          ))}
        </div>
      </div>

      <AnimatePresence>
        {activeMenu && (
          <motion.div
            ref={menuRef}
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            className={`bg-white border-t-2 border-primary/10 relative z-40 ${
              isDistrictDropdownOpen ? "" : "overflow-hidden"
            }`}
          >
            <div className="max-w-4xl mx-auto p-4 space-y-4">
              {activeMenu === "region" && (
                <div className="space-y-4">
                  <div className="grid grid-cols-4 gap-2">
                    {[
                      "서울",
                      "경기",
                      "대전",
                      "인천",
                      "대구",
                      "부산",
                      "광주",
                      "제주",
                    ].map((r) => (
                      <button
                        key={r}
                        onClick={() => {
                          setSearchKeywords((prev) => ({
                            ...(prev ?? { keywords: [] }),
                            region: r,
                            district: "",
                          }));
                          setIsDistrictDropdownOpen(false);
                        }}
                        className={`px-1 py-2 rounded-md text-sm transition-all border ${
                          searchKeywords?.region === r
                            ? "bg-primary/80 text-white border-primary/80"
                            : "bg-transparent text-primary/70 border-primary/70"
                        }`}
                      >
                        {r}
                      </button>
                    ))}
                  </div>

                  {searchKeywords?.region && (
                    <div className="relative">
                      <AnimatePresence>
                        {isDistrictDropdownOpen && (
                          <motion.div
                            initial={{ opacity: 0, y: 10 }}
                            animate={{ opacity: 1, y: 0 }}
                            exit={{ opacity: 0, y: 10 }}
                            className="absolute z-50 w-full bottom-full mb-2 bg-white border-2 border-primary/50 rounded-md shadow-lg max-h-60 overflow-y-auto no-scrollbar"
                          >
                            <div className="p-1">
                              {(
                                districts[
                                  searchKeywords.region as keyof typeof districts
                                ] || []
                              ).map((d) => (
                                <button
                                  key={d}
                                  onClick={() => {
                                    setSearchKeywords((prev) => ({
                                      ...(prev ?? { keywords: [] }),
                                      district: d,
                                    }));
                                    setIsDistrictDropdownOpen(false);
                                  }}
                                  className={`w-full text-left px-4 py-2.5 text-sm rounded-md transition-colors ${
                                    searchKeywords?.district === d
                                      ? "bg-primary/80 text-white"
                                      : "text-primary/70 hover:bg-gray-50"
                                  }`}
                                >
                                  {d}
                                </button>
                              ))}
                            </div>
                          </motion.div>
                        )}
                      </AnimatePresence>

                      <button
                        onClick={() =>
                          setIsDistrictDropdownOpen(!isDistrictDropdownOpen)
                        }
                        className="w-full px-4 py-2.5 bg-white border-2 border-primary/50 rounded-md flex items-center justify-between text-primary transition-all hover:border-primary"
                      >
                        <span className="text-sm font-medium">
                          {searchKeywords?.district || "상세 지역을 선택하세요"}
                        </span>
                        <motion.span
                          animate={{ rotate: isDistrictDropdownOpen ? 180 : 0 }}
                          className="text-xs"
                        >
                          ▼
                        </motion.span>
                      </button>
                    </div>
                  )}
                </div>
              )}

              {activeMenu === "date" && (
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="text-[10px] font-bold text-primary/60 block mb-1">
                      시작일
                    </label>
                    <input
                      type="date"
                      value={searchKeywords?.startDate || ""}
                      min={new Date().toISOString().split("T")[0]}
                      onChange={(e) => {
                        const newStart = e.target.value;

                        setSearchKeywords((prev) => {
                          const base: ChatKeywords = prev ?? { keywords: [] };
                          const currentEnd = base.endDate || "";
                          let newEnd = currentEnd;

                          if (currentEnd) {
                            const startDate = new Date(newStart);
                            const endDate = new Date(currentEnd);
                            const diffTime =
                              endDate.getTime() - startDate.getTime();
                            const diffDays = Math.ceil(
                              diffTime / (1000 * 60 * 60 * 24)
                            );

                            if (diffDays < 0 || diffDays > 2) {
                              newEnd = newStart;
                            }
                          } else {
                            newEnd = newStart;
                          }

                          return {
                            ...base,
                            startDate: newStart,
                            endDate: newEnd,
                          };
                        });
                      }}
                      className="w-full px-3 py-2 text-xs border border-primary/20 rounded-md outline-none focus:border-primary/40"
                    />
                  </div>

                  <div>
                    <label className="text-[10px] font-bold text-primary/60 block mb-1">
                      종료일 (최대 2박)
                    </label>
                    <input
                      type="date"
                      value={searchKeywords?.endDate || ""}
                      min={searchKeywords?.startDate || ""}
                      max={
                        searchKeywords?.startDate
                          ? (() => {
                              const d = new Date(searchKeywords.startDate);
                              d.setDate(d.getDate() + 2);
                              return d.toISOString().split("T")[0];
                            })()
                          : ""
                      }
                      onChange={(e) =>
                        setSearchKeywords((prev) => ({
                          ...(prev ?? { keywords: [] }),
                          endDate: e.target.value,
                        }))
                      }
                      className="w-full px-3 py-2 text-xs border border-primary/20 rounded-md outline-none focus:border-primary/40"
                    />
                  </div>
                </div>
              )}

              {activeMenu === "keywords" && (
                <div className="grid grid-cols-4 gap-2">
                  {[
                    "에그타르트",
                    "바삭한",
                    "휘낭시에",
                    "소금빵",
                    "크로와상",
                    "식빵",
                    "단팥빵",
                    "카스테라",
                  ].map((k) => (
                    <button
                      key={k}
                      onClick={() => handleKeywordToggle(k)}
                      className={`px-1 py-2 rounded-md text-sm transition-all border ${
                        searchKeywords?.keywords?.includes(k)
                          ? "bg-primary/80 text-white border-primary/80"
                          : "bg-transparent text-primary/70 border-primary/70"
                      }`}
                    >
                      {k}
                    </button>
                  ))}
                </div>
              )}

              {activeMenu === "transport" && (
                <div className="grid grid-cols-3 gap-2">
                  {["도보", "자동차", "대중교통"].map((t) => (
                    <button
                      key={t}
                      onClick={() =>
                        setSearchKeywords((prev) => ({
                          ...(prev ?? { keywords: [] }),
                          transport: t,
                        }))
                      }
                      className={`px-1 py-2 rounded-md text-sm transition-all border ${
                        searchKeywords?.transport === t
                          ? "bg-primary/80 text-white border-primary/80"
                          : "bg-transparent text-primary/70 border-primary/70"
                      }`}
                    >
                      {t}
                    </button>
                  ))}
                </div>
              )}

              <div className="pt-2">
                <button
                  onClick={() => setActiveMenu(null)}
                  className="w-full py-2 bg-primary/80 text-white text-md rounded-md hover:bg-primary/80 transition-colors"
                >
                  선택 완료
                </button>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      <div className="bg-white/95 backdrop-blur-md border-t border-primary/10 sticky bottom-0 z-30">
        <div className="max-w-4xl mx-auto px-4 py-3">
          <div className="flex items-center gap-3">
            <input
              type="text"
              value={inputValue}
              onChange={(e) => setInputValue(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  handleSendMessage();
                }
              }}
              placeholder="원하시는 키워드를 선택하신 후 메세지를 전송해주세요!"
              className="flex-1 px-4 py-2.5 bg-gray-50 text-primary text-sm rounded-md border border-transparent focus:border-primary/20 outline-none transition-all placeholder:text-primary/30"
            />
            <motion.button
              onClick={() => handleSendMessage()}
              whileTap={{ scale: 0.9 }}
              className="p-2 bg-white text-primary rounded-lg shadow-xs shadow-primary/20 hover:bg-primary/40 transition-colors"
            >
              <span className="text-xl">⌯⌲</span>
            </motion.button>
          </div>
        </div>
      </div>

      <AnimatePresence>
        {isModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setIsModalOpen(false)}
              className="absolute inset-0 bg-black/40 backdrop-blur-sm"
            />
            <motion.div
              initial={{ opacity: 0, scale: 0.9, y: 20 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.9, y: 20 }}
              className="bg-white rounded-lg p-6 border-2 border-primary w-full max-w-md relative z-10"
            >
              <div className="text-center mb-6">
                <div className="w-16 h-16 bg-primary/10 rounded-full flex items-center justify-center text-3xl mx-auto mb-4">
                  <img src={cake} alt="cake" />
                </div>
                <h3 className="text-2xl font-bold text-primary">루트 저장하기</h3>
                <p className="text-primary/30 mt-1">
                  저장할 루트의 이름을 정해주세요.
                </p>
              </div>

              <div className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-primary mb-1 ml-1">
                    루트 이름
                  </label>
                  <input
                    type="text"
                    value={routeName}
                    onChange={(e) => setRouteName(e.target.value)}
                    placeholder="루트 이름을 입력하세요"
                    autoFocus
                    className="w-full px-3 py-2 bg-white border-2 border-primary/50 rounded-xl outline-none focus:border-primary/20 transition-all text-primary"
                  />
                </div>

                <div className="flex gap-3 pt-3">
                  <button
                    onClick={() => setIsModalOpen(false)}
                    className="flex-1 py-2 px-3 bg-transparent border-2 border-primary/20 text-primary rounded-xl font-bold hover:bg-primary/10 transition-colors"
                  >
                    취소
                  </button>
                  <button
                    onClick={confirmSaveRoute}
                    className="flex-[2] py-3 px-3 bg-primary text-white rounded-xl font-bold hover:bg-primary/90 transition-all active:scale-95"
                  >
                    루트 저장
                  </button>
                </div>
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      <LoginRequiredModal
        isOpen={isLoginModalOpen}
        onClose={() => setIsLoginModalOpen(false)}
      />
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

  const handleLoginClick = () => {
    const currentPath = window.location.pathname + window.location.search;
    navigate(`/login?redirect=${encodeURIComponent(currentPath)}`);
  };

  return (
    <AnimatePresence>
      {isOpen && (
        <div className="fixed inset-0 z-[100] flex items-center justify-center p-4">
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            className="absolute inset-0 bg-black/60 backdrop-blur-sm"
          />
          <motion.div
            initial={{ opacity: 0, scale: 0.9, y: 20 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.9, y: 20 }}
            className="bg-white rounded-lg p-6 border-2 border-primary w-[400px] max-w-md relative z-10"
          >
            <div className="text-center">
              <div className="w-16 h-16 bg-primary/10 rounded-full flex items-center justify-center text-3xl mx-auto mb-6 mt-4">
                <img src={cake} alt="cake" />
              </div>
              <h3 className="text-xl font-bold text-primary mb-2">
                로그인이 필요한 서비스입니다
              </h3>
              <p className="text-primary/50 mb-8">
                루트 저장 기능을 이용하시려면
                <br />
                로그인이 필요합니다.
              </p>

              <div className="flex flex-col gap-3">
                <button
                  onClick={handleLoginClick}
                  className="w-full py-4 border-2 border-primary text-primary rounded-2xl font-bold hover:bg-primary/5"
                >
                  로그인하러 가기
                </button>
                <button
                  onClick={onClose}
                  className="w-full py-4 border-2 border-primary/50 text-primary/50 rounded-2xl font-bold hover:bg-primary/5"
                >
                  나중에 하기
                </button>
              </div>
            </div>
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
}