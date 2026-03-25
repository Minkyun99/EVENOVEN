// src/app/pages/ChatPage.tsx

import { useNavigate } from "react-router";
import { motion, AnimatePresence } from "motion/react";
import { useRef, useEffect, useState } from "react";
import Header from "../components/Header";
import cake from "../assets/breads/cake.png";
import pretzel from "../assets/breads/pretzel.png";
import RollCake from "../assets/breads/rollcake.png";
import bus from "../assets/options/bus.png";
import calender from "../assets/options/calender.png";
import heart from "../assets/options/heart.png";
import region from "../assets/options/region.png";

import { useChatStore } from "../../store/Chat";
import { useUserStore } from "../../store/User";
import { useUIStore } from "../../store/UI";
import { useBakeryNavigation } from "../../hooks/Navigations";

import KakaoMap from "../components/KakaoMap";

import { fetchMe } from "../api/Auth";
import { saveRoute } from "../api/Route";
import { buildAuthHeaders } from "../api/Common";

import type {
  Message,
  ChatKeywords,
  RecommendationBakery,
} from "../types/Chat";
import type { UserInfo } from "../types/Auth";

import { parseBakeryRouteResponse } from "../../utils/ParseBakeryRouteResponse";

import type { Bakery } from "../types/Bakery";

const CHAT_SESSION_ID_STORAGE = "chat_session_id";
const GUEST_SESSION_KEY_STORAGE = "guest_session_key";
const GUEST_CHAT_LOCKED_STORAGE = "guest_chat_locked";

interface SessionCreateResponse {
  success?: boolean;
  code?: string;
  message?: string;
  data?: {
    sessionId?: string;
  };
  session_id?: string;
  id?: string;
}

interface ClaimSessionResponse {
  success?: boolean;
  code?: string;
  message?: string;
  data?: {
    sessionId?: string;
    merged?: boolean;
  };
}

interface ChatHistoryItem {
  id?: number;
  role: string;
  content: string;
  createdAt?: string;
}

interface ChatHistoryResponse {
  success?: boolean;
  code?: string;
  message?: string;
  data?: {
    content?: ChatHistoryItem[];
  };
}

interface SendMessageResponse {
  success?: boolean;
  code?: string;
  message?: string;
  data?: {
    sessionId?: string;
    userMessage?: string;
    assistantMessage?: string;
    recommendedBakeries?: RecommendationBakery[];
    createdAt?: string;
  };
}

const normalizeRole = (role: string): "user" | "bot" => {
  const upper = role?.toUpperCase?.() ?? "";
  if (upper === "USER") return "user";
  return "bot";
};

const ensureGuestSessionKey = () => {
  const existing = localStorage.getItem(GUEST_SESSION_KEY_STORAGE);
  if (existing) return existing;

  const created = crypto.randomUUID();
  localStorage.setItem(GUEST_SESSION_KEY_STORAGE, created);
  return created;
};

const createChatSession = async (guestSessionKey?: string): Promise<string> => {
  const response = await fetch("/api/v1/chat/sessions", {
    method: "POST",
    headers: buildAuthHeaders(),
    body: JSON.stringify(guestSessionKey ? { guestSessionKey } : {}),
  });

  if (!response.ok) {
    throw new Error("세션 생성 실패");
  }

  const data: SessionCreateResponse = await response.json();
  const sessionId = data?.data?.sessionId ?? data?.session_id ?? data?.id;

  if (!sessionId) {
    throw new Error("sessionId가 응답에 없습니다.");
  }

  return sessionId;
};

const claimGuestSession = async (
  guestSessionKey: string
): Promise<{ sessionId: string; merged: boolean }> => {
  const response = await fetch("/api/v1/chat/sessions/claim", {
    method: "POST",
    headers: buildAuthHeaders(),
    body: JSON.stringify({ guestSessionKey }),
  });

  if (response.status === 409) {
    throw new Error("ALREADY_CLAIMED");
  }

  if (!response.ok) {
    throw new Error("게스트 세션 귀속 실패");
  }

  const data: ClaimSessionResponse = await response.json();
  const sessionId = data?.data?.sessionId;

  if (!sessionId) {
    throw new Error("claim 응답에 sessionId가 없습니다.");
  }

  return {
    sessionId,
    merged: Boolean(data?.data?.merged),
  };
};

const fetchHistory = async (sessionId: string): Promise<ChatHistoryItem[]> => {
  const response = await fetch(`/api/v1/chat/sessions/${sessionId}/history`, {
    method: "GET",
    headers: buildAuthHeaders(),
  });

  if (!response.ok) {
    throw new Error("채팅 기록 불러오기 실패");
  }

  const data: ChatHistoryResponse = await response.json();
  return Array.isArray(data?.data?.content) ? data.data.content : [];
};

const postChatMessage = async (
  sessionId: string,
  payload: {
    message: string;
    keyword: ChatKeywords;
  }
): Promise<Response> => {
  return fetch(`/api/v1/chat/sessions/${sessionId}/messages`, {
    method: "POST",
    headers: buildAuthHeaders(),
    body: JSON.stringify(payload),
  });
};

const parseSendMessageResponse = async (
  response: Response
): Promise<SendMessageResponse> => {
  if (!response.ok) {
    throw new Error(`메시지 전송 실패: ${response.status}`);
  }

  return response.json();
};

function normalizeBakeryName(name: string) {
  return name.replace(/\s+/g, "").trim();
}

function findMatchedBakery(
  parsedName: string,
  recommendations?: RecommendationBakery[]
) {
  if (!recommendations?.length) return undefined;

  const normalizedTarget = normalizeBakeryName(parsedName);

  return (
    recommendations.find((item) => {
      return normalizeBakeryName(item.name || "") === normalizedTarget;
    }) ||
    recommendations.find((item) => {
      const candidate = normalizeBakeryName(item.name || "");
      return (
        candidate.includes(normalizedTarget) ||
        normalizedTarget.includes(candidate)
      );
    })
  );
}

function findMatchedBakeryByCard(
  card: { name: string },
  index: number,
  recommendations?: RecommendationBakery[]
) {
  if (!recommendations?.length) return undefined;

  const byIndex = index >= 0 ? recommendations[index] : undefined;
  if (byIndex) return byIndex;

  return findMatchedBakery(card.name, recommendations);
}

export default function ChatPage() {
  const navigate = useNavigate();
  const { navigateToBakery } = useBakeryNavigation();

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

  const user = useUserStore((state) => state.user);
  const setUser = useUserStore((state) => state.setUser);
  const isAuthLoading = useUserStore((state) => state.isAuthLoading);
  const setIsAuthLoading = useUserStore((state) => state.setIsAuthLoading);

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

  const [isGuestMode, setIsGuestMode] = useState(false);
  const [isGuestLocked, setIsGuestLocked] = useState(false);
  const [guestSessionKey, setGuestSessionKey] = useState<string | null>(null);
  const [expandedRouteKeys, setExpandedRouteKeys] = useState<
    Record<number, boolean>
  >({});

  const buildDefaultKeywords = (): ChatKeywords => {
    const today = new Date().toISOString().split("T")[0];

    return {
      region: searchKeywords?.region || "서울",
      district: searchKeywords?.district || "중구",
      startDate: searchKeywords?.startDate || today,
      endDate: searchKeywords?.endDate || today,
      keywords: searchKeywords?.keywords || [],
      transport: searchKeywords?.transport || "대중교통",
    };
  };

  const openLoginRequired = () => {
    setIsLoginModalOpen(true);
  };

  const guardGuestAction = () => {
    if (isGuestMode && isGuestLocked) {
      openLoginRequired();
      return true;
    }
    return false;
  };

  const handleShareRoute = async (
    parsedRoute: ReturnType<typeof parseBakeryRouteResponse>
  ) => {
    try {
      const routeTitle = parsedRoute.visitDate
        ? `${parsedRoute.visitDate} 빵집 추천 코스`
        : "빵집 추천 코스";

      const routeLines = parsedRoute.bakeries.map((card, index) => {
        const arrival = card.arrivalTime ? `도착 ${card.arrivalTime}` : "";
        const departure = card.nextDepartureTime
          ? `출발 ${card.nextDepartureTime}`
          : "";
        return `${index + 1}. ${card.name} ${[arrival, departure]
          .filter(Boolean)
          .join(" · ")}`.trim();
      });

      const shareText = [
        `요청하신 방문 기간/시간(${
          parsedRoute.visitDate ?? "선택한 날짜"
        } 하루)을 고려해서 (대중교통 이동 기준 동선 포함) 아래와 같이 코스를 구성했습니다.`,
        parsedRoute.assumedStartTime
          ? `${parsedRoute.assumedStartTime} 출발 기준`
          : "",
        typeof parsedRoute.totalMoveMinutes === "number"
          ? `총 이동시간 약 ${parsedRoute.totalMoveMinutes}분`
          : "",
        "",
        ...routeLines,
      ]
        .filter(Boolean)
        .join("\n");

      if (navigator.share) {
        await navigator.share({
          title: routeTitle,
          text: shareText,
        });
        return;
      }

      await navigator.clipboard.writeText(shareText);
      alert("추천 코스가 클립보드에 복사되었습니다.");
    } catch (error) {
      console.error("공유 실패:", error);
      alert("공유 중 문제가 발생했습니다.");
    }
  };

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

  useEffect(() => {
    if (isAuthLoading) return;

    let cancelled = false;

    const initializeSession = async () => {
      try {
        const storedSessionId = localStorage.getItem(CHAT_SESSION_ID_STORAGE);
        const storedGuestKey = localStorage.getItem(GUEST_SESSION_KEY_STORAGE);
        const storedGuestLocked =
          localStorage.getItem(GUEST_CHAT_LOCKED_STORAGE) === "true";

        if (!cancelled) {
          setIsGuestLocked(storedGuestLocked);
        }

        if (user) {
          if (!cancelled) {
            setIsGuestMode(false);
          }

          if (storedSessionId) {
            if (!cancelled) {
              setSessionId(storedSessionId);
              setIsGuestLocked(false);
            }
            return;
          }

          if (storedGuestKey) {
            try {
              const claimed = await claimGuestSession(storedGuestKey);

              localStorage.setItem(CHAT_SESSION_ID_STORAGE, claimed.sessionId);
              localStorage.removeItem(GUEST_CHAT_LOCKED_STORAGE);
              localStorage.removeItem(GUEST_SESSION_KEY_STORAGE);

              if (!cancelled) {
                setSessionId(claimed.sessionId);
                setIsGuestLocked(false);
                setGuestSessionKey(null);
              }
              return;
            } catch (error) {
              console.error("게스트 세션 귀속 실패:", error);

              localStorage.removeItem(GUEST_CHAT_LOCKED_STORAGE);
              localStorage.removeItem(GUEST_SESSION_KEY_STORAGE);

              const newSessionId = await createChatSession();
              localStorage.setItem(CHAT_SESSION_ID_STORAGE, newSessionId);

              if (!cancelled) {
                setSessionId(newSessionId);
                setIsGuestLocked(false);
                setGuestSessionKey(null);
              }
              return;
            }
          }

          const newSessionId = await createChatSession();
          localStorage.setItem(CHAT_SESSION_ID_STORAGE, newSessionId);

          if (!cancelled) {
            setSessionId(newSessionId);
            setIsGuestLocked(false);
          }
          return;
        }

        if (!cancelled) {
          setIsGuestMode(true);
        }

        const guestKey = storedGuestKey || ensureGuestSessionKey();

        if (!cancelled) {
          setGuestSessionKey(guestKey);
        }

        if (storedSessionId) {
          if (!cancelled) {
            setSessionId(storedSessionId);
          }
          return;
        }

        const newGuestSessionId = await createChatSession(guestKey);
        localStorage.setItem(CHAT_SESSION_ID_STORAGE, newGuestSessionId);

        if (!cancelled) {
          setSessionId(newGuestSessionId);
        }
      } catch (error) {
        console.error("세션 초기화 실패:", error);
      }
    };

    initializeSession();

    return () => {
      cancelled = true;
    };
  }, [user, isAuthLoading, setSessionId]);

  useEffect(() => {
    const loadChatHistory = async () => {
      if (!sessionId) return;

      try {
        setIsLoading(true);

        const data = await fetchHistory(sessionId);

        if (Array.isArray(data) && data.length > 0) {
          const historyMessages: Message[] = data.map((chat, index) => ({
            id: chat.id ?? Date.now() + index,
            session_id: sessionId,
            text: chat.content,
            role: normalizeRole(chat.role),
            timestamp: chat.createdAt ? new Date(chat.createdAt) : new Date(),
          }));

          setMessages(historyMessages);
        } else {
          const initialMessage: Message = {
            id: Date.now(),
            session_id: sessionId,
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
            session_id: sessionId,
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

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isLoading]);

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
    if (guardGuestAction()) return;

    const messageText = textOverride || inputValue;
    let currentSessionId =
      localStorage.getItem(CHAT_SESSION_ID_STORAGE) || sessionId;

    if (!messageText.trim()) return;

    if (!currentSessionId) {
      console.error("sessionId가 없습니다.");
      return;
    }

    const finalKeywords = buildDefaultKeywords();
    setSearchKeywords(finalKeywords);

    const userMessage: Message = {
      id: Date.now(),
      session_id: currentSessionId,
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

      const payload = {
        message: userMessage.text,
        keyword: finalKeywords,
      };

      let response = await postChatMessage(currentSessionId, payload);

      if (response.status === 401 && user) {
        const refreshedSessionId = await createChatSession();
        localStorage.setItem(CHAT_SESSION_ID_STORAGE, refreshedSessionId);
        setSessionId(refreshedSessionId);
        currentSessionId = refreshedSessionId;

        response = await postChatMessage(currentSessionId, payload);
      }

      const data = await parseSendMessageResponse(response);

      const botMessage: Message = {
        id: Date.now() + 1,
        session_id: currentSessionId,
        text: data?.data?.assistantMessage ?? "응답이 없습니다.",
        role: "bot",
        timestamp: data?.data?.createdAt
          ? new Date(data.data.createdAt)
          : new Date(),
        recommendations: Array.isArray(data?.data?.recommendedBakeries)
          ? data.data.recommendedBakeries
          : undefined,
        isSaved: false,
      };

      addMessage(botMessage);

      if (isGuestMode) {
        setIsGuestLocked(true);
        localStorage.setItem(GUEST_CHAT_LOCKED_STORAGE, "true");
      }
    } catch (error: any) {
      console.error(error);

      let errorText = "메시지 전송 중 오류가 발생했어요. 다시 시도해주세요.";

      if (String(error?.message).includes("503")) {
        errorText = "현재 추천 서버가 불안정합니다. 잠시 후 다시 시도해주세요.";
      }

      const errorMessage: Message = {
        id: Date.now() + 2,
        session_id: currentSessionId,
        text: errorText,
        role: "bot",
        timestamp: new Date(),
      };

      addMessage(errorMessage);
    } finally {
      setIsLoading(false);
    }
  };

  const handleSaveRoute = async (messageId: number) => {
    if (!user || (isGuestMode && isGuestLocked)) {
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
    대구: [
      "남구",
      "달서구",
      "달성군",
      "동구",
      "북구",
      "서구",
      "수성구",
      "중구",
    ],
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

                {(() => {
                  const parsedRoute = (() => {
                    if (message.role !== "bot") return null;
                    try {
                      return parseBakeryRouteResponse(message.text);
                    } catch (error) {
                      console.error("parseBakeryRouteResponse 실패:", error);
                      return null;
                    }
                  })();

                  if (
                    message.role === "bot" &&
                    parsedRoute &&
                    parsedRoute.bakeries.length > 0
                  ) {
                    // KakaoMap은 latitude/longitude가 유효한 숫자여야 마커를 렌더링함
                    const mapBakeries: Bakery[] = (message.recommendations || [])
                      .filter((b) => {
                        const lat = Number(b.latitude);
                        const lng = Number(b.longitude);
                        return Number.isFinite(lat) && Number.isFinite(lng) && lat !== 0 && lng !== 0;
                      })
                      .map((b) => ({
                        id: String(b.id || b.bakeryId || ""),
                        bakeryId: String(b.bakeryId || b.id || ""),
                        name: b.name || "",
                        slug: b.slug || "",
                        address: b.address || b.roadAddress || b.jibunAddress || "",
                        roadAddress: b.roadAddress || "",
                        jibunAddress: b.jibunAddress || "",
                        district: b.district || "",
                        latitude: Number(b.latitude),
                        longitude: Number(b.longitude),
                      }));
                    const isExpanded = Boolean(expandedRouteKeys[message.id]);

                    const visibleBakeryItems = (
                      isExpanded
                        ? parsedRoute.bakeries
                        : parsedRoute.bakeries.slice(0, 3)
                    ).map((card) => {
                      const originalIndex = parsedRoute.bakeries.findIndex(
                        (item) =>
                          item.rank === card.rank && item.name === card.name
                      );

                      return {
                        card,
                        matched: findMatchedBakeryByCard(
                          card,
                          originalIndex,
                          message.recommendations
                        ),
                      };
                    });

                    return (
                      <div className="w-full max-w-[85%] space-y-4">
                        <div className="px-4 py-3 border-2 bg-white border-primary/20 text-primary rounded-lg shadow-xs">
                          <p className="text-sm leading-6 whitespace-pre-wrap">
                            요청하신 방문 기간/시간(
                            {parsedRoute.visitDate ?? "선택한 날짜"} 하루)을
                            고려해서 (대중교통 이동 기준 동선 포함) 아래와 같이
                            코스를 구성했습니다.
                            {"\n"}
                            {parsedRoute.assumedStartTime
                              ? `${parsedRoute.assumedStartTime} 출발 기준`
                              : "출발 기준"}
                            이며,
                            {typeof parsedRoute.totalMoveMinutes === "number"
                              ? ` 총 이동시간은 약 ${parsedRoute.totalMoveMinutes}분입니다.`
                              : " 총 이동시간을 함께 고려했습니다."}
                          </p>
                        </div>

                        {message.recommendations &&
                          message.recommendations.length > 0 && (
                            <div className="relative w-full max-w-[380px] drop-shadow-sm mt-2">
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
                                      OVUNI&apos;S PICK
                                    </h3>
                                  </div>
                                  <p className="text-primary text-[10px] font-mono tracking-widest">
                                    {parsedRoute.visitDate
                                      ? parsedRoute.visitDate.replaceAll(
                                          "-",
                                          ". "
                                        ) + "."
                                      : new Date().toLocaleDateString()}
                                  </p>
                                </div>

                                <div className="bg-black/3 h-52 mb-4 border-2 border-dashed border-primary/40 group relative overflow-hidden transition-colors hover:bg-black/5">
                                <KakaoMap
                                  bakeries={mapBakeries}
                                  className="w-full h-full"
                                />
                                  <div className="absolute inset-0 bg-black/40 flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity z-20 pointer-events-none">
                                    <span className="text-white text-[10px] px-3 py-1 border border-white rounded-full">
                                      지도로 크게 보기
                                    </span>
                                  </div>
                                </div>

                                <div className="flex gap-2 mb-4 mt-2">
                                  <button
                                    type="button"
                                    onClick={() => handleShareRoute(parsedRoute)}
                                    className="flex-1 py-2.5 rounded-none font-bold transition-all border-2 border-primary text-[10px] font-mono tracking-widest flex items-center justify-center gap-2 bg-transparent text-primary hover:bg-black/5 uppercase"
                                  >
                                    지도 공유하기
                                  </button>

                                  <motion.button
                                    whileHover={
                                      !message.isSaved ? { scale: 1.02 } : {}
                                    }
                                    whileTap={
                                      !message.isSaved ? { scale: 0.98 } : {}
                                    }
                                    onClick={
                                      !message.isSaved
                                        ? () => handleSaveRoute(message.id)
                                        : undefined
                                    }
                                    disabled={message.isSaved}
                                    className={`flex-1 py-2.5 rounded-none font-bold transition-all border-2 border-primary text-[10px] font-mono tracking-widest flex items-center justify-center gap-2 ${
                                      message.isSaved
                                        ? "bg-black/5 text-primary cursor-default border-dashed"
                                        : "bg-transparent text-primary hover:bg-black/5 uppercase"
                                    }`}
                                  >
                                    {message.isSaved
                                      ? "ROUTE KEPT"
                                      : "KEEP THIS ROUTE"}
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
                            </div>
                          )}

                        <details
                          open={isExpanded}
                          className="w-full rounded-2xl border border-primary/15 bg-white"
                        >
                          <summary
                            onClick={(e) => {
                              e.preventDefault();
                              setExpandedRouteKeys((prev) => ({
                                ...prev,
                                [message.id]: !prev[message.id],
                              }));
                            }}
                            className="cursor-pointer list-none px-4 py-3 flex items-center justify-between"
                          >
                            <span className="text-sm font-bold text-primary">
                              추천 빵집 리스트
                            </span>
                            <span className="text-xs font-semibold text-primary/70">
                              {isExpanded
                                ? "접기"
                                : `${parsedRoute.bakeries.length}곳 중 3곳 보기`}
                            </span>
                          </summary>

                          <div className="px-4 pb-4 space-y-3">
                            {visibleBakeryItems.map(({ card, matched }) => {
                              const bakeryId =
                                matched?.id ||
                                matched?.bakeryId ||
                                (matched as any)?.bakery_id;
                              const slug =
                                matched?.slug ||
                                (matched as any)?.slug_en ||
                                (matched as any)?.slug_ko;
                              const canOpenDetail = Boolean(bakeryId && slug);
                              // 디버그: 개발 중 id/slug 확인
                              if (!canOpenDetail && matched) {
                                console.warn("[ChatPage] canOpenDetail=false", {
                                  name: card.name,
                                  matchedId: matched?.id,
                                  matchedBakeryId: matched?.bakeryId,
                                  matchedSlug: matched?.slug,
                                  matched,
                                });
                              }

                              return (
                                <button
                                  key={`${card.rank}-${card.name}`}
                                  type="button"
                                  disabled={!canOpenDetail}
                                  onClick={() => {
                                    if (!bakeryId || !slug) return;
                                    navigateToBakery(slug, bakeryId);
                                  }}
                                  className={`w-full rounded-2xl border px-4 py-4 text-left transition-all ${
                                    canOpenDetail
                                      ? "border-primary/15 bg-white hover:bg-primary/5"
                                      : "border-gray-200 bg-gray-50 cursor-not-allowed"
                                  }`}
                                >
                                  <div className="flex justify-between items-start gap-3">
                                    <div className="min-w-0">
                                      <p className="text-[11px] text-primary/40">
                                        추천 {card.rank}
                                      </p>
                                      <h4 className="text-base font-bold text-primary break-words">
                                        {card.name}
                                      </h4>
                                      <p className="text-sm text-primary/60 break-words">
                                        {card.address ||
                                          card.district ||
                                          "위치 정보 없음"}
                                      </p>
                                    </div>

                                    {typeof card.rating === "number" && (
                                      <div className="shrink-0 rounded-full border border-primary/15 px-3 py-1 text-sm font-semibold text-primary bg-white">
                                        ★ {card.rating}
                                      </div>
                                    )}
                                  </div>

                                  <div className="mt-3 flex flex-wrap gap-2 text-xs text-primary/75">
                                    {card.arrivalTime && (
                                      <span className="rounded-full bg-primary/5 px-2.5 py-1">
                                        도착 {card.arrivalTime}
                                      </span>
                                    )}

                                    {card.nextDepartureTime && (
                                      <span className="rounded-full bg-primary/5 px-2.5 py-1">
                                        출발 {card.nextDepartureTime}
                                      </span>
                                    )}

                                    {typeof card.waitMinutes === "number" && (
                                      <span className="rounded-full bg-primary/5 px-2.5 py-1">
                                        대기 {card.waitMinutes}분
                                      </span>
                                    )}

                                    {card.stationName &&
                                      typeof card.stationWalkMinutes ===
                                        "number" && (
                                        <span className="rounded-full bg-primary/5 px-2.5 py-1">
                                          {card.stationName} 도보{" "}
                                          {card.stationWalkMinutes}분
                                        </span>
                                      )}
                                  </div>

                                  <div className="mt-3 flex items-center justify-end">
                                    <span
                                      className={`text-xs font-semibold ${
                                        canOpenDetail
                                          ? "text-primary/70"
                                          : "text-gray-400"
                                      }`}
                                    >
                                      {canOpenDetail
                                        ? "누르면 상세 페이지로 이동"
                                        : "상세 정보 없음"}
                                    </span>
                                  </div>
                                </button>
                              );
                            })}

                            {parsedRoute.bakeries.length > 3 && !isExpanded && (
                              <div className="flex justify-center pt-1">
                                <button
                                  type="button"
                                  onClick={() =>
                                    setExpandedRouteKeys((prev) => ({
                                      ...prev,
                                      [message.id]: true,
                                    }))
                                  }
                                  className="rounded-full border border-primary/20 bg-white px-4 py-2 text-sm font-semibold text-primary hover:bg-primary/5 transition"
                                >
                                  더보기 ({parsedRoute.bakeries.length - 3}개 더
                                  보기)
                                </button>
                              </div>
                            )}
                          </div>
                        </details>
                      </div>
                    );
                  }

                  return (
                    <div
                      className={`px-4 py-1.5 border-2 inline-block ${
                        message.role === "bot"
                          ? "bg-white border-primary/20 text-primary rounded-lg shadow-xs"
                          : "bg-white border-primary text-primary rounded-lg shadow-xs"
                      }`}
                    >
                      <p className="text-primary whitespace-pre-wrap break-words text-sm">
                        {message.text}
                      </p>
                    </div>
                  );
                })()}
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
                    animate={{
                      rotate: [0, 2, 0, -2, 0],
                      y: [0, -2, 0, -2, 0],
                    }}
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

          {isGuestMode && isGuestLocked && (
            <div className="mt-3 rounded-xl border border-primary/20 bg-white px-4 py-3 text-sm text-primary text-center">
              게스트 체험이 완료되었습니다. 로그인하면 이전 대화를 이어서 계속
              사용할 수 있어요.
            </div>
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
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 12 }}
            className="max-w-4xl w-full mx-auto px-3 pb-3"
          >
            <div className="bg-white border-2 border-primary/30 rounded-xl p-4 shadow-sm space-y-4">
              {activeMenu === "region" && (
                <div className="space-y-3">
                  <div className="grid grid-cols-4 gap-2">
                    {Object.keys(districts).map((city) => (
                      <button
                        key={city}
                        onClick={() =>
                          setSearchKeywords((prev) => ({
                            ...(prev ?? { keywords: [] }),
                            region: city,
                            district: undefined,
                          }))
                        }
                        className={`px-2 py-2 rounded-md text-sm transition-all border ${
                          searchKeywords?.region === city
                            ? "bg-primary/80 text-white border-primary/80"
                            : "bg-transparent text-primary/70 border-primary/70"
                        }`}
                      >
                        {city}
                      </button>
                    ))}
                  </div>

                  {searchKeywords?.region && (
                    <div className="relative">
                      <AnimatePresence>
                        {isDistrictDropdownOpen && (
                          <motion.div
                            initial={{ opacity: 0, y: 8 }}
                            animate={{ opacity: 1, y: 0 }}
                            exit={{ opacity: 0, y: 8 }}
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
              onChange={(e) => {
                if (guardGuestAction()) return;
                setInputValue(e.target.value);
              }}
              onClick={() => {
                if (guardGuestAction()) return;
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  handleSendMessage();
                }
              }}
              disabled={isGuestMode && isGuestLocked}
              placeholder={
                isGuestMode && isGuestLocked
                  ? "로그인 후 계속 대화를 이어갈 수 있어요"
                  : "원하시는 키워드를 선택하신 후 메세지를 전송해주세요!"
              }
              className="flex-1 px-4 py-2.5 bg-gray-50 text-primary text-sm rounded-md border border-transparent focus:border-primary/20 outline-none transition-all placeholder:text-primary/30 disabled:opacity-60 disabled:cursor-not-allowed"
            />
            <motion.button
              onClick={() => {
                if (guardGuestAction()) return;
                handleSendMessage();
              }}
              whileTap={{ scale: 0.9 }}
              disabled={isGuestMode && isGuestLocked}
              className="p-2 bg-white text-primary rounded-lg shadow-xs shadow-primary/20 hover:bg-primary/40 transition-colors disabled:opacity-60 disabled:cursor-not-allowed"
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
                <h3 className="text-2xl font-bold text-primary">
                  루트 저장하기
                </h3>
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
        isGuestLocked={isGuestMode && isGuestLocked}
      />
    </div>
  );
}

function LoginRequiredModal({
  isOpen,
  onClose,
  isGuestLocked,
}: {
  isOpen: boolean;
  onClose: () => void;
  isGuestLocked?: boolean;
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
                {isGuestLocked ? (
                  <>
                    게스트 체험 1회가 완료되었습니다.
                    <br />
                    로그인하면 이전 대화를 이어서 사용할 수 있습니다.
                  </>
                ) : (
                  <>
                    루트 저장 기능을 이용하시려면
                    <br />
                    로그인이 필요합니다.
                  </>
                )}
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