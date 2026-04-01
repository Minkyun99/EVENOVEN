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
import { getMyRoutes, saveRoute } from "../api/Route";
import {
  softEndChatSession,
  endChatSession as apiEndChatSession,
  createSession as createChatSession,
  claimGuestSession,
} from "../api/Session";
import { fetchChatHistory as fetchHistory, sendChatMessage as postChatMessage } from "../api/Chat";

import type {
  Message,
  ChatKeywords,
  RecommendationBakery,
} from "../types/Chat";
import type { RouteItem } from "../types/Route";
import type { UserInfo } from "../types/Auth";

import { parseBakeryRouteResponse } from "../../utils/ParseBakeryRouteResponse";
import { fetchBakeriesByKeyword } from "../api/SearchPage";

import type { Bakery } from "../types/Bakery";

const SESSION_ID_STORAGE = "session_id";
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

// Local API functions moved to centralized api directory

function normalizeBakeryName(name: string) {
  return name.replace(/\s+/g, "").trim();
}

function extractRegionTitleFromText(text?: string): string | null {
  if (!text) return null;

  const normalized = text.replace(/\s+/g, " ").trim();

  // 예: "서울시 서초구", "서울 서초구", "부산 해운대구", "인천 동구"
  const fullMatch = normalized.match(
    /([가-힣]+(?:특별시|광역시|자치시|도|시))\s+([가-힣]+(?:구|군|시))/
  );
  if (fullMatch) {
    return `${fullMatch[1]} ${fullMatch[2]}`;
  }

  // 예: "서울 서초구"처럼 짧은 시/도 표기
  const shortMatch = normalized.match(
    /([가-힣]+)\s+([가-힣]+(?:구|군|시))/
  );
  if (shortMatch) {
    return `${shortMatch[1]} ${shortMatch[2]}`;
  }

  return null;
}

function resolveRouteRegionTitle(params: {
  parsedRegion?: string;
  searchRegion?: string;
  searchDistrict?: string;
  userText?: string;
}): string {
  const fromParsed = params.parsedRegion?.trim();
  if (fromParsed) return fromParsed;

  const fromUserText = extractRegionTitleFromText(params.userText);
  if (fromUserText) return fromUserText;

  const hasExplicitSearchRegion =
    params.searchRegion &&
    params.searchDistrict &&
    !(params.searchRegion === "서울" && params.searchDistrict === "중구");

  if (hasExplicitSearchRegion) {
    return `${params.searchRegion} ${params.searchDistrict}`;
  }

  if (params.searchRegion && params.searchRegion !== "서울") {
    return params.searchRegion;
  }

  if (params.searchRegion && params.searchDistrict) {
    return `${params.searchRegion} ${params.searchDistrict}`;
  }

  return "서울";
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

// Soft-end and End session logic moved to src/app/api/Session.ts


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

  const handleEndChat = async () => {
    if (!sessionId) {
      navigate("/");
      return;
    }
    if (window.confirm("진행 중인 채팅 내용을 삭제하시겠습니까?")) {
      try {
        await apiEndChatSession(sessionId);
        localStorage.removeItem(SESSION_ID_STORAGE);
        setSessionId(null);
        navigate("/");
      } catch (e) {
        console.error("채팅 종료 실패", e);
        alert("채팅 삭제에 실패했습니다.");
      }
    }
  };

  const backHandledRef = useRef(false);

  const fireSoftEnd = (id?: string | null) => {
    if (!id || backHandledRef.current) return;
    backHandledRef.current = true;

    softEndChatSession(id).catch((e) => {
      console.error("소프트 종료 실패", e);
    });
  };

  const handleBack = () => {
    fireSoftEnd(sessionId);
    navigate(-1);
  };

  useEffect(() => {
    const handlePopState = () => {
      fireSoftEnd(sessionId);
    };

    window.addEventListener("popstate", handlePopState);

    return () => {
      window.removeEventListener("popstate", handlePopState);
    };
  }, [sessionId]);

  const fetchUserSavedRoutes = async () => {
    if (!user) return;
    try {
      const routes = await getMyRoutes();
      setSavedRoutes(routes);
    } catch (error) {
      console.error("저장된 루트 조회 실패:", error);
    }
  };

  useEffect(() => {
    if (user && !isAuthLoading) {
      fetchUserSavedRoutes();
    }
  }, [user, isAuthLoading]);

  useEffect(() => {
    backHandledRef.current = false;
  }, [sessionId]);

  const setIsAuthLoading = useUserStore((state) => state.setIsAuthLoading);

  const isModalOpen = useUIStore((state) => state.isModalOpen);
  const setIsModalOpen = useUIStore((state) => state.setIsModalOpen);

  const isLoginModalOpen = useUIStore((state) => state.isLoginModalOpen);
  const setIsLoginModalOpen = useUIStore((state) => state.setIsLoginModalOpen);

  const routeName = useUIStore((state) => state.routeName);
  const setRouteName = useUIStore((state) => state.setRouteName);

  const [savingRouteTarget, setSavingRouteTarget] = useState<{
    messageId: number;
    day: number;
  } | null>(null);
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
  // 히스토리 API는 세션당 최초 1회만 호출
  const historyLoadedRef = useRef<string | null>(null);

  const [isGuestMode, setIsGuestMode] = useState(false);
  const [isGuestLocked, setIsGuestLocked] = useState(false);
  const [guestSessionKey, setGuestSessionKey] = useState<string | null>(null);
  const [isMenuExpanded, setIsMenuExpanded] = useState(false);
  const [isRouteSavedModalOpen, setIsRouteSavedModalOpen] = useState(false);
  const [expandedRouteKeys, setExpandedRouteKeys] = useState<Record<string, boolean>>({});
  const [savedRoutes, setSavedRoutes] = useState<RouteItem[]>([]);
  const [savedDayRouteKeys, setSavedDayRouteKeys] = useState<Record<string, boolean>>({});

function extractRegionDistrictFromText(text?: string): {
  region?: string;
  district?: string;
  } {
    if (!text) return {};

    const normalized = text.replace(/\s+/g, " ").trim();

    const fullMatch = normalized.match(
      /([가-힣]+(?:특별시|광역시|자치시|도|시))\s+([가-힣]+(?:구|군|시))/
    );
    if (fullMatch) {
      return {
        region: fullMatch[1],
        district: fullMatch[2],
      };
    }

    const shortMatch = normalized.match(
      /([가-힣]+)\s+([가-힣]+(?:구|군|시))/
    );
    if (shortMatch) {
      return {
        region: shortMatch[1],
        district: shortMatch[2],
      };
    }

    return {};
  }

  const buildDefaultKeywords = (messageText?: string): ChatKeywords => {
    const today = new Date().toISOString().split("T")[0];
    const parsedFromText = extractRegionDistrictFromText(messageText);

    return {
      region: searchKeywords?.region || parsedFromText.region || "서울",
      district: searchKeywords?.district || parsedFromText.district || "중구",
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
        `요청하신 방문 기간/시간(${parsedRoute.visitDate ?? "선택한 날짜"
        } 하루)을 고려해서 (대중교통 이동 기준 동선 포함) 아래와 같이 코스를 구성했습니다.`,
        parsedRoute.assumedStartTime
          ? `${parsedRoute.assumedStartTime} 출발 기준`
          : "",
        parsedRoute.durationText
          ? `총 소요 시간 약 ${parsedRoute.durationText}`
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
        const token = localStorage.getItem("accessToken");
        if (!token) {
          setUser(null);
          return;
        }
        const data: UserInfo | null = await fetchMe();
        setUser(data);
      } catch (error) {
        // Only log truly unexpected errors, 401 is handled by fetchMe returning null
        if (error instanceof Error && !error.message.includes("401")) {
          console.error("사용자 정보 조회 실패:", error);
        }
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
        const storedSessionId = localStorage.getItem(SESSION_ID_STORAGE);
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

          // Case 1: Already have a logged-in session, and NO guest session to claim
          if (storedSessionId && !storedGuestKey) {
            if (!cancelled) {
              setSessionId(storedSessionId);
            }
            return;
          }

          // Case 2: Returning from login with a guest session to claim
          if (storedGuestKey) {
            try {
              const claimed = await claimGuestSession(storedGuestKey);

              // "로그인 하면 생성된다고" -> Persistent storage for members
              localStorage.setItem(SESSION_ID_STORAGE, claimed.sessionId);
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

              // Create fresh member session
              const newSessionId = await createChatSession();
              localStorage.setItem(SESSION_ID_STORAGE, newSessionId);

              if (!cancelled) {
                setSessionId(newSessionId);
                setIsGuestLocked(false);
                setGuestSessionKey(null);
              }
              return;
            }
          }

          // Case 3: Logged in but no persistent session stored yet
          const newSessionId = await createChatSession();
          localStorage.setItem(SESSION_ID_STORAGE, newSessionId);

          if (!cancelled) {
            setSessionId(newSessionId);
            setIsGuestLocked(false);
            setGuestSessionKey(null);
          }
          return;
        }

        // Guest Flow
        if (!cancelled) {
          setIsGuestMode(true);
        }

        const guestKey = storedGuestKey || ensureGuestSessionKey();

        if (!cancelled) {
          setGuestSessionKey(guestKey);
        }

        // Fetch the sessionId from the backend but DO NOT save it to localStorage for guests
        const activeGuestSessionId = await createChatSession({ guestSessionKey: guestKey });

        if (!cancelled) {
          setSessionId(activeGuestSessionId);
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
    // sessionId가 없거나 이미 해당 세션의 히스토리를 불러온 경우 스킵
    if (!sessionId) return;
    if (historyLoadedRef.current === sessionId) return;

    // 이 sessionId로는 최초 1회만 실행되도록 즉시 마킹
    historyLoadedRef.current = sessionId;

    const loadChatHistory = async () => {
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
          setMessages([{
            id: Date.now(),
            session_id: sessionId,
            text: "안녕하세요, 저는 오브니에요•‿•",
            role: "bot",
            timestamp: new Date(),
          }]);
        }
      } catch (error) {
        console.error("채팅 기록 조회 실패:", error);
        // 에러 시 인사 메시지 표시 (messages는 이 시점에 비어있으므로 바로 세팅)
        setMessages([{
          id: Date.now(),
          session_id: sessionId,
          text: "안녕하세요, 저는 오브니에요•‿•",
          role: "bot",
          timestamp: new Date(),
        }]);
      } finally {
        setIsLoading(false);
      }
    };

    loadChatHistory();
  }, [sessionId]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isLoading]);

  const closeAllSelectionMenus = () => {
    setActiveMenu(null);
    setIsMenuExpanded(false);
    setIsDistrictDropdownOpen(false);
  };

  const clearSelectedKeywords = () => {
    setSearchKeywords((prev) => ({
      ...(prev ?? {
        region: undefined,
        district: undefined,
        startDate: undefined,
        endDate: undefined,
        transport: undefined,
        keywords: [],
      }),
      keywords: [],
    }));
  };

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

  const handleRegionToggle = (selectedRegion: string) => {
    setSearchKeywords((prev) => {
      const base: ChatKeywords = prev ?? {
        keywords: [],
        region: undefined,
        district: undefined,
        startDate: undefined,
        endDate: undefined,
        transport: undefined,
      };

      const isSameRegion = base.region === selectedRegion;

      return {
        ...base,
        region: isSameRegion ? undefined : selectedRegion,
        district: isSameRegion ? undefined : base.district,
      };
    });

    if (searchKeywords?.region === selectedRegion) {
      setIsDistrictDropdownOpen(false);
    }
  };

  const handleDistrictToggle = (selectedDistrict: string) => {
    setSearchKeywords((prev) => {
      const base: ChatKeywords = prev ?? {
        keywords: [],
        region: undefined,
        district: undefined,
        startDate: undefined,
        endDate: undefined,
        transport: undefined,
      };

      return {
        ...base,
        district: base.district === selectedDistrict ? undefined : selectedDistrict,
      };
    });
  };

  const handleTransportToggle = (selectedTransport: string) => {
    setSearchKeywords((prev) => {
      const base: ChatKeywords = prev ?? {
        keywords: [],
        region: undefined,
        district: undefined,
        startDate: undefined,
        endDate: undefined,
        transport: undefined,
      };

      return {
        ...base,
        transport:
          base.transport === selectedTransport ? undefined : selectedTransport,
      };
    });
  };

  const handleSendMessage = async (textOverride?: string) => {
    if (guardGuestAction()) return;

    const messageText = textOverride || inputValue;
    let currentSessionId =
      localStorage.getItem(SESSION_ID_STORAGE) ||
      sessionId;

    if (!messageText.trim()) return;

    if (!currentSessionId) {
      console.error("sessionId가 없습니다.");
      return;
    }

    const finalKeywords = buildDefaultKeywords(messageText);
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
        localStorage.setItem(SESSION_ID_STORAGE, refreshedSessionId);
        setSessionId(refreshedSessionId);
        currentSessionId = refreshedSessionId;

        response = await postChatMessage(currentSessionId, payload);
      }

      const data = await response.json();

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

  const handleSaveRouteDay = async (messageId: number, day: number) => {
    if (!user || (isGuestMode && isGuestLocked)) {
      setIsLoginModalOpen(true);
      return;
    }

    const targetMsg = messages.find((m) => m.id === messageId);
      if (!targetMsg) return;

      const targetIndex = messages.findIndex((m) => m.id === messageId);
      const lastUserMessage =
        targetIndex > 0
          ? [...messages.slice(0, targetIndex)]
              .reverse()
              .find((m) => m.role === "user")
          : undefined;

      const parsedForTitle = parseBakeryRouteResponse(targetMsg.text);
      const targetDay = parsedForTitle.days.find((d) => d.day === day);
      if (!targetDay || targetDay.bakeries.length === 0) {
        alert("저장할 빵집 루트 정보를 찾을 수 없습니다.");
        return;
      }

      const regionTitle = resolveRouteRegionTitle({
        parsedRegion: parsedForTitle?.region,
        searchRegion: searchKeywords?.region,
        searchDistrict: searchKeywords?.district,
        userText: lastUserMessage?.text,
      });

    setSavingRouteTarget({ messageId, day });
    setRouteName(`${regionTitle} ${day}일차 빵집 투어`);
    setIsModalOpen(true);
  };

  const confirmSaveRoute = async () => {
    if (!savingRouteTarget) {
      alert("저장 대상이 없습니다.");
      return;
    }

    const targetMessage = messages.find((m) => m.id === savingRouteTarget.messageId);
    if (!targetMessage) {
      alert("대상 메시지를 찾을 수 없습니다.");
      return;
    }

    const parsedRoute = parseBakeryRouteResponse(targetMessage.text);
    const targetDay = parsedRoute.days.find((d) => d.day === savingRouteTarget.day);

    if (!targetDay || targetDay.bakeries.length === 0) {
      alert("저장할 빵집 루트 정보를 찾을 수 없습니다.");
      setSavingRouteTarget(null);
      setIsModalOpen(false);
      return;
    }

    const bakeryIds: string[] = targetDay.bakeries
      .map((card, idx) => {
        if (card.bakeryId) return card.bakeryId;

        const normalizedName = normalizeBakeryName(card.name);
        let matched = targetMessage.recommendations?.find(
          (r: any) => normalizeBakeryName(r.name) === normalizedName
        );

        if (!matched) {
          matched = targetMessage.recommendations?.find((r: any) => {
            const rn = normalizeBakeryName(r.name);
            return rn.includes(normalizedName) || normalizedName.includes(rn);
          });
        }

        if (!matched && targetMessage.recommendations?.[idx]) {
          matched = targetMessage.recommendations[idx];
        }

        return matched?.id ?? matched?.bakeryId ?? null;
      })
      .filter((id): id is string => Boolean(id));

    if (bakeryIds.length === 0) {
      alert("저장할 빵집 ID를 찾을 수 없습니다. 추천 결과를 다시 받아보세요.");
      setSavingRouteTarget(null);
      setIsModalOpen(false);
      return;
    }

    const targetIndex = messages.findIndex((m) => m.id === savingRouteTarget.messageId);
    const lastUserMessage =
      targetIndex > 0
        ? [...messages.slice(0, targetIndex)]
            .reverse()
            .find((m) => m.role === "user")
        : undefined;

    const regionFallback = resolveRouteRegionTitle({
      parsedRegion: parsedRoute.region,
      searchRegion: searchKeywords?.region,
      searchDistrict: searchKeywords?.district,
      userText: lastUserMessage?.text,
    });

    const title =
      routeName.trim() ||
      `${regionFallback} ${savingRouteTarget.day}일차 빵집 투어`;

    try {
      await saveRoute({ title, bakeryIds });

      const savedKey = `${savingRouteTarget.messageId}-${savingRouteTarget.day}`;
      setSavedDayRouteKeys((prev) => ({
        ...prev,
        [savedKey]: true,
      }));

      await fetchUserSavedRoutes();

      setSavingRouteTarget(null);
      setIsModalOpen(false);
      setIsRouteSavedModalOpen(true);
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
      <Header title="루트 추천" onBack={handleBack} />

      <div className="flex-1 overflow-y-auto max-w-4xl w-full mx-auto px-4 py-6 no-scrollbar">
        <div className="space-y-4">
          {messages.map((message) => (
            <motion.div
              key={message.id}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              className={`flex ${message.role === "bot" ? "justify-start" : "justify-end"
                }`}
            >
              <div
                className={`flex items-end gap-2 w-full ${message.role === "bot" ? "" : "flex-row-reverse"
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
                      const res = parseBakeryRouteResponse(message.text);
                      return res;
                    } catch (error) {
                      console.error("parseBakeryRouteResponse 실패:", error);
                      return null;
                    }
                  })();

                  if (
                    message.role === "bot" &&
                    parsedRoute &&
                    parsedRoute.days.length > 0 &&
                    parsedRoute.days.some((d) => d.bakeries.length > 0)
                  ) {
                    const matchBakery = (card: any, idx: number) => {
                      let matched = message.recommendations?.find(
                        (r: any) => normalizeBakeryName(r.name) === normalizeBakeryName(card.name)
                      );

                      if (!matched) {
                        matched = message.recommendations?.find((r: any) => {
                          const rn = normalizeBakeryName(r.name);
                          const cn = normalizeBakeryName(card.name);
                          return rn.includes(cn) || cn.includes(rn);
                        });
                      }

                      if (!matched && message.recommendations?.[idx]) {
                        matched = message.recommendations[idx];
                      }

                      return matched;
                    };

                    const regionTitle = resolveRouteRegionTitle({
                      parsedRegion: parsedRoute.region,
                      searchRegion: searchKeywords?.region,
                      searchDistrict: searchKeywords?.district,
                      userText: (() => {
                        const targetIndex = messages.findIndex((m) => m.id === message.id);
                        const lastUserMessage =
                          targetIndex > 0
                            ? [...messages.slice(0, targetIndex)]
                                .reverse()
                                .find((m) => m.role === "user")
                            : undefined;

                        return lastUserMessage?.text;
                      })(),
                    });

                    return (
                      <div className="max-w-[85%] space-y-4">
                        {/* ✅ 추가: 안내 메시지 */}
                        <div className="bg-white border-2 border-primary/20 rounded-lg px-4 py-3 text-sm text-primary">
                          요청하신 방문 기간을 고려해서 {regionTitle} 코스를 구성했습니다.
                          <br />
                          {parsedRoute.assumedStartTime && `${parsedRoute.assumedStartTime} 출발 기준, `}
                          {parsedRoute.durationText && `총 소요 시간은 약 ${parsedRoute.durationText}입니다.`}
                        </div>
                        {parsedRoute.days.map((dayRoute) => {
                          const routeCardKey = `${message.id}-${dayRoute.day}`;
                          const isExpanded = !!expandedRouteKeys[routeCardKey];
                          const isSaved = !!savedDayRouteKeys[routeCardKey];

                          const mapBakeries = dayRoute.bakeries
                            .map((card, idx) => {
                              const matched = matchBakery(card, idx);
                              const lat = card.lat ?? (matched?.latitude || matched?.lat || matched?.y);
                              const lon = card.lon ?? (matched?.longitude || matched?.lng || matched?.x);

                              if (!lat || !lon) return null;

                              return {
                                id: matched?.id || matched?.bakeryId || card.bakeryId || `temp-${card.name}`,
                                name: card.name,
                                address: card.address,
                                latitude: lat,
                                longitude: lon,
                              };
                            })
                            .filter(Boolean) as any[];

                          return (
                            <div
                              key={routeCardKey}
                              className="flex flex-col items-center w-full overflow-visible"
                            >
                              <motion.div
                                layout
                                className="w-full max-w-[380px] relative mx-auto overflow-visible"
                              >
                                <div
                                  className="absolute inset-0 bg-white shadow-[0_10px_40px_rgba(0,0,0,0.1)] pointer-events-none"
                                  style={{
                                    WebkitMaskImage:
                                      "radial-gradient(circle at 10px 0, transparent 4px, black 5px), radial-gradient(circle at 10px 100%, transparent 4px, black 5px), linear-gradient(black, black)",
                                    WebkitMaskSize: "20px 12px, 20px 12px, 100% calc(100% - 24px)",
                                    WebkitMaskPosition: "0 top, 0 bottom, 0 12px",
                                    WebkitMaskRepeat: "repeat-x, repeat-x, no-repeat",
                                  }}
                                />

                                <div
                                  className={`px-6 relative z-10 transition-all ${isExpanded ? "py-10" : "py-6 cursor-pointer"
                                    }`}
                                  onClick={() => {
                                    setExpandedRouteKeys((prev) => ({
                                      ...prev,
                                      [routeCardKey]: !prev[routeCardKey],
                                    }));
                                  }}
                                >
                                  <div className="flex justify-between items-center mb-6">
                                    <div className="bg-primary text-white px-3 py-1 rounded-full text-[10px] font-bold tracking-wider uppercase">
                                      {dayRoute.day}일차 PICK
                                    </div>
                                    <div className="text-[11px] font-mono text-primary/60">
                                      {dayRoute.date
                                        ? dayRoute.date.replaceAll("-", ". ") + "."
                                        : parsedRoute.visitDate
                                          ? parsedRoute.visitDate.replaceAll("-", ". ") + "."
                                          : ""}
                                    </div>
                                  </div>

                                  <AnimatePresence mode="wait">
                                    {isExpanded ? (
                                      <motion.div
                                        key="expanded"
                                        initial={{ opacity: 0, height: 0 }}
                                        animate={{ opacity: 1, height: "auto" }}
                                        exit={{ opacity: 0, height: 0 }}
                                        className="overflow-hidden"
                                      >
                                        <div
                                          className="bg-black/5 h-50 mb-6 border border-dashed border-primary/20 relative overflow-hidden rounded-sm"
                                          onClick={(e) => e.stopPropagation()}
                                        >
                                          <KakaoMap
                                            bakeries={mapBakeries}
                                            className="w-full h-full"
                                            hideControls={true}
                                            showRoute={true}
                                          />
                                          <div className="absolute inset-0 bg-black/5 pointer-events-none" />
                                        </div>

                                        <div className="space-y-4 mb-8">

                                          {dayRoute.bakeries.map((card, idx) => {
                                            const matched = matchBakery(card, idx);
                                            const bakeryId =
                                              matched?.id ||
                                              matched?.bakeryId ||
                                              (matched as any)?.bakery_id ||
                                              card.bakeryId;
                                            const slug =
                                              matched?.slug ||
                                              (matched as any)?.slug_en ||
                                              (matched as any)?.slug_ko;

                                            return (
                                              <div
                                                key={`${routeCardKey}-${card.name}-${idx}`}
                                                className="rounded-md border-2 border-primary/10 px-4 py-3 hover:bg-primary/5 transition"
                                              >
                                                <div
                                                  className="group cursor-pointer flex justify-between items-baseline"
                                                  onClick={async (e) => {
                                                    e.stopPropagation();
                                                    if (bakeryId && slug) {
                                                      navigateToBakery(slug, bakeryId);
                                                    } else {
                                                      try {
                                                        const searchData = await fetchBakeriesByKeyword(card.name, 0, 1);
                                                        if (searchData.success && searchData.data?.content?.[0]) {
                                                          const found = searchData.data.content[0];
                                                          navigateToBakery(found.slug || card.name, found.id);
                                                        }
                                                      } catch (err) {
                                                        console.error(err);
                                                      }
                                                    }
                                                  }}
                                                >
                                                  <div className="flex flex-col">
                                                    <span className="text-md font-bold text-primary group-hover:underline">
                                                      {card.name}
                                                    </span>
                                                    <span className="text-xs text-primary/60 mt-0.5">
                                                      {matched?.address || card.address || "주소 정보 없음"}
                                                    </span>
                                                    <span className="text-[12px] text-primary/60 mt-1">
                                                      {`도착 ${card.arrivalTime || "--:--"} · ${card.waitMinutes || 0
                                                        }분 대기 · ${card.nextDepartureTime || "--:--"
                                                        } 출발`}
                                                    </span>
                                                  </div>
                                                  <div className="flex items-center gap-1 shrink-0 ml-2">
                                                    <span className="text-[10px] text-primary/60">★</span>
                                                    <span className="text-[11px] font-bold text-primary">
                                                      {card.rating ? card.rating.toFixed(1) : "0.0"}
                                                    </span>
                                                  </div>
                                                </div>
                                              </div>
                                            );
                                          })}
                                        </div>

                                        <div className="pt-6 border-t-2 border-dashed border-primary/10">
                                          <motion.button
                                            whileTap={!isSaved ? { scale: 0.98 } : undefined}
                                            disabled={isSaved}
                                            onClick={(e) => {
                                              e.stopPropagation();
                                              if (!isSaved) handleSaveRouteDay(message.id, dayRoute.day);
                                            }}
                                            className={`w-full py-3 text-[10px] font-bold border-2 transition-all uppercase tracking-[0.2em] ${isSaved
                                              ? "bg-primary/10 text-primary/40 border-dashed border-primary/10 cursor-not-allowed"
                                              : "bg-white text-primary border-primary hover:bg-primary/5"
                                              }`}
                                          >
                                            {isSaved ? "ROUTE SAVED" : `SAVE ROUTE`}
                                          </motion.button>
                                        </div>
                                      </motion.div>
                                    ) : (
                                      <motion.div
                                        key="collapsed"
                                        initial={{ opacity: 0 }}
                                        animate={{ opacity: 1 }}
                                        exit={{ opacity: 0 }}
                                        className="text-center py-2"
                                      >
                                        <span className="text-[11px] font-bold text-primary/50">
                                          {`Tap to view ${dayRoute.day}일차 plan (${dayRoute.bakeries.length} bakeries)`}
                                        </span>
                                      </motion.div>
                                    )}
                                  </AnimatePresence>
                                </div>
                              </motion.div>
                            </div>
                          );
                        })}
                      </div>
                    );
                  }

                  return (
                    <div
                      className={`px-4 py-1.5 border-2 inline-block ${message.role === "bot"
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
            <div className="mt-3 flex flex-col gap-2">
              {/* 안내 문구 */}
              <div className="rounded-xl border border-primary/20 bg-white px-4 py-3 text-sm text-primary text-center">
                게스트 체험이 완료되었습니다. <br />
                로그인하면 이전 대화를 이어서 계속 사용할 수 있어요.
              </div>

              {/* 로그인 버튼 */}
              <button
                onClick={() => {
                  const currentPath = window.location.pathname + window.location.search;
                  navigate(`/login?redirect=${encodeURIComponent(currentPath)}`);
                }}
                className="w-full py-3 bg-primary/80 text-white rounded-xl font-bold text-sm shadow-md hover:bg-primary/80 transition-all active:scale-[0.98]"
              >
                로그인하고 계속하기
              </button>
            </div>
          )}

          <div ref={messagesEndRef} />
        </div>
      </div>

      <div className="bg-white/95 backdrop-blur-md border-t border-primary/10 sticky bottom-0 z-30">
        <div
          className="max-w-4xl mx-auto px-4 py-3 relative"
          style={{ paddingBottom: "calc(0.75rem + env(safe-area-inset-bottom, 0px))" }}
        >

          {/* Menu Trigger & Modal */}
          <div className="absolute bottom-[calc(100%+8px)] right-4 z-50 flex flex-col gap-2">
            <button
              onClick={handleEndChat}
              className="w-10 h-10 rounded-full bg-primary/40 text-white flex items-center justify-center shadow-lg backdrop-blur-sm transition-all hover:bg-primary/60"
              title="채팅 종료"
            >
              <span className="text-xl">×</span>
            </button>
            <button
              onClick={() => setIsMenuExpanded(!isMenuExpanded)}
              className="w-10 h-10 rounded-full bg-primary/40 text-white flex items-center justify-center shadow-lg backdrop-blur-sm transition-all hover:bg-primary/60"
            >
              {isMenuExpanded ? "✕" : "⋮"}
            </button>

            <AnimatePresence>
              {isMenuExpanded && (
                <motion.div
                  initial={{ opacity: 0, y: 10, scale: 0.95 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, y: 10, scale: 0.95 }}
                  className="absolute bottom-12 right-0 w-80 bg-white border-2 border-primary/20 rounded-xl shadow-xl overflow-hidden flex flex-col"
                >
                  <div className="grid grid-cols-2 gap-0.5 bg-primary/10">
                    {menuItems.map((item) => (
                      <motion.button
                        key={item.id}
                        whileTap={{ scale: 0.98 }}
                        onClick={() => {
                          setActiveMenu(activeMenu === item.id ? null : item.id);
                        }}
                        className={`flex flex-col items-center justify-center p-4 text-primary transition-colors ${activeMenu === item.id ? "bg-primary/40" : "bg-white"
                          } ${activeMenu === item.id ? "text-white" : "text-primar/60"}`}
                      >
                        <span className="text-xl mb-1">{item.icon}</span>
                        <span className="text-[10px] font-bold">{item.label}</span>
                      </motion.button>
                    ))}
                  </div>

                  <AnimatePresence mode="wait">
                    {activeMenu && (
                      <motion.div
                        key={activeMenu}
                        initial={{ opacity: 0, height: 0 }}
                        animate={{ opacity: 1, height: "auto" }}
                        exit={{ opacity: 0, height: 0 }}
                        className="border-t-2 border-primary/10 bg-white p-4 overflow-y-auto max-h-[400px] no-scrollbar"
                      >
                        {activeMenu === "region" && (
                          <div className="space-y-3">
                            <div className="grid grid-cols-4 gap-1.5">
                              {Object.keys(districts).map((city) => (
                                <button
                                  key={city}
                                  onClick={() => handleRegionToggle(city) }
                                  className={`px-1 py-1.5 rounded-md text-[10px] transition-all border font-bold ${searchKeywords?.region === city
                                    ? "bg-primary/40 text-white border-primary/40"
                                    : "bg-transparent text-primary/70 border-primary/20"
                                    }`}
                                >
                                  {city}
                                </button>
                              ))}
                            </div>

                            {searchKeywords?.region && (
                              <div className="relative">
                                <button
                                  onClick={() =>
                                    setIsDistrictDropdownOpen(!isDistrictDropdownOpen)
                                  }
                                  className="w-full px-3 py-2 border border-primary/20 rounded-md flex items-center justify-between text-primary/80 transition-all hover:border-primary/40"
                                >
                                  <span className="text-xs font-bold">
                                    {searchKeywords?.district || "상세 지역 선택"}
                                  </span>
                                  <motion.span
                                    animate={{ rotate: isDistrictDropdownOpen ? 180 : 0 }}
                                    className="text-[10px]"
                                  >
                                    ▼
                                  </motion.span>
                                </button>

                                <AnimatePresence>
                                  {isDistrictDropdownOpen && (
                                    <motion.div
                                      initial={{ opacity: 0, y: 4 }}
                                      animate={{ opacity: 1, y: 0 }}
                                      exit={{ opacity: 0, y: 4 }}
                                      className="mt-1 bg-white border border-primary/20 rounded-md shadow-lg max-h-40 overflow-y-auto no-scrollbar shadow-primary/10"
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
                                              handleDistrictToggle(d);
                                              setIsDistrictDropdownOpen(false);
                                            }}
                                            className={`w-full text-left px-3 py-2 text-xs rounded transition-colors ${searchKeywords?.district === d
                                              ? "bg-primary/10 text-primary/80 font-bold"
                                              : "text-primary/80 hover:bg-gray-50"
                                              }`}
                                          >
                                            {d}
                                          </button>
                                        ))}
                                      </div>
                                    </motion.div>
                                  )}
                                </AnimatePresence>
                              </div>
                            )}
                          </div>
                        )}

                        {activeMenu === "date" && (
                          <div className="space-y-3">
                            <div className="space-y-1">
                              <label className="text-[9px] font-bold text-primary/80 uppercase">Start Date</label>
                              <input
                                type="date"
                                value={searchKeywords?.startDate || ""}
                                min={new Date().toISOString().split("T")[0]}
                                onChange={(e) => {
                                  const newStart = e.target.value;
                                  setSearchKeywords((prev) => {
                                    const base: ChatKeywords = prev ?? { keywords: [] };
                                    return { ...base, startDate: newStart, endDate: newStart };
                                  });
                                }}
                                className="w-full px-2 py-1.5 text-xs text-primary border border-primary/20 rounded-md outline-none focus:border-primary/40"
                              />
                            </div>
                            <div className="space-y-1">
                              <label className="text-[9px] font-bold text-primary/80 uppercase">End Date</label>
                              <input
                                type="date"
                                value={searchKeywords?.endDate || ""}
                                min={searchKeywords?.startDate || ""}
                                max={searchKeywords?.startDate ? (() => {
                                  const d = new Date(searchKeywords.startDate);
                                  d.setDate(d.getDate() + 2);
                                  return d.toISOString().split("T")[0];
                                })() : ""}
                                onChange={(e) => setSearchKeywords((prev) => ({ ...(prev ?? { keywords: [] }), endDate: e.target.value }))}
                                className="w-full px-2 py-1.5 text-xs text-primary border border-primary/20 rounded-md outline-none focus:border-primary/40"
                              />
                            </div>
                          </div>
                        )}

                        {activeMenu === "keywords" && (
                          <div className="grid grid-cols-3 gap-1.5">
                            {[
                              "베이글", "휘낭시에", "소금빵",
                              "에그타르트", "바게트", "스콘",
                            ].map((k) => (
                              <button
                                key={k}
                                onClick={() => handleKeywordToggle(k)}
                                className={`px-1 py-2 rounded-md text-[10px] transition-all border font-bold ${searchKeywords?.keywords?.includes(k)
                                  ? "bg-primary/40 text-white border-primary/40"
                                  : "bg-transparent text-primary/80 border-primary/40"
                                  }`}
                              >
                                {k}
                              </button>
                            ))}
                          </div>
                        )}

                        {activeMenu === "transport" && (
                          <div className="grid grid-cols-3 gap-1.5">
                            {["도보", "자동차", "대중교통"].map((t) => (
                              <button
                                key={t}
                                onClick={() => handleTransportToggle(t)}
                                className={`px-1 py-3 rounded-md text-xs transition-all border font-bold ${searchKeywords?.transport === t
                                  ? "bg-primary/40 text-white border-primary/40"
                                  : "bg-transparent text-primary/80 border-primary/40"
                                  }`}
                              >
                                {t}
                              </button>
                            ))}
                          </div>
                        )}

                        <div className="mt-4">
                          <button
                            onClick={() => {
                              closeAllSelectionMenus();
                            }}
                            className="w-full py-2.5 bg-primary/40 text-white text-[10px] font-bold uppercase tracking-widest rounded-md hover:bg-primary/30 transition-colors"
                          >
                            Confirm Selection
                          </button>
                        </div>
                      </motion.div>
                    )}
                  </AnimatePresence>
                </motion.div>
              )}
            </AnimatePresence>
          </div>

          <div className="flex items-center gap-3">
            <input
              type="text"
              value={inputValue}
              onChange={(e) => {
                if (guardGuestAction()) return;
                setInputValue(e.target.value);
              }}
              onKeyDown={async (e) => {
                if (e.key === "Enter" && !isLoading) {
                  await handleSendMessage();
                  clearSelectedKeywords();
                  closeAllSelectionMenus();
                }
              }}
              disabled={isLoading || (isGuestMode && isGuestLocked)}
              placeholder={
                isGuestMode && isGuestLocked
                  ? "로그인 후 계속 대화를 이어갈 수 있어요"
                  : isLoading
                    ? "오브니가 답변을 준비하고 있어요..."
                    : "원하시는 키워드를 선택하신 후 메세지를 전송해주세요!"
              }
              className="flex-1 px-4 py-2.5 bg-gray-50 text-primary text-sm rounded-md border border-transparent focus:border-primary/20 outline-none transition-all placeholder:text-primary/30 disabled:opacity-60 disabled:cursor-not-allowed"
            />
            <motion.button
              onClick={async () => {
                if (guardGuestAction()) return;
                if (!isLoading) {
                  await handleSendMessage();
                  clearSelectedKeywords();
                  closeAllSelectionMenus();
                }
              }}
              whileTap={!isLoading ? { scale: 0.9 } : undefined}
              disabled={isLoading || (isGuestMode && isGuestLocked)}
              className="p-2 bg-white text-primary rounded-lg shadow-xs shadow-primary/20 hover:bg-primary/40 transition-colors disabled:opacity-60 disabled:cursor-not-allowed"
            >
              {isLoading ? (
                <div className="w-5 h-5 border-2 border-primary/30 border-t-primary rounded-full animate-spin" />
              ) : (
                <span className="text-xl">⌯⌲</span>
              )}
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
                    className="flex-[2] py-3 px-3 bg-primary/70 text-white rounded-xl font-bold hover:bg-primary/50 transition-all active:scale-95"
                  >
                    루트 저장
                  </button>
                </div>
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* 루트 저장 성공 모달 */}
      <AnimatePresence>
        {isRouteSavedModalOpen && (
          <div className="fixed inset-0 z-[110] flex items-center justify-center p-4">
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setIsRouteSavedModalOpen(false)}
              className="absolute inset-0 bg-black/40 backdrop-blur-sm"
            />
            <motion.div
              initial={{ opacity: 0, scale: 0.85, y: 24 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.85, y: 24 }}
              transition={{ type: "spring", stiffness: 260, damping: 22 }}
              className="bg-white rounded-2xl p-8 border-2 border-primary w-full max-w-sm relative z-10 text-center"
            >
              <motion.div
                initial={{ scale: 0 }}
                animate={{ scale: 1 }}
                transition={{ type: "spring", stiffness: 300, damping: 18, delay: 0.1 }}
                className="w-20 h-20 bg-primary/10 rounded-full flex items-center justify-center mx-auto mb-5"
              >
                <img src={cake} alt="cake" className="w-12 h-12 object-contain" />
              </motion.div>

              <h3 className="text-xl font-bold text-primary mb-2">
                루트 저장 성공!
              </h3>
              <p className="text-primary/60 text-sm leading-relaxed mb-7">
                나의 지도에서 저장된 루트를
                <br />
                확인해보세요!
              </p>

              <div className="flex flex-col gap-2">
                <button
                  onClick={() => {
                    setIsRouteSavedModalOpen(false);
                    navigate("/map");
                  }}
                  className="w-full py-4 border-2 border-primary text-primary rounded-md font-bold shadow-xs hover:bg-primary/10 shadow-primary/20 transition-transform active:scale-95"
                >
                  나의 지도 보러가기
                </button>
                <button
                  onClick={() => setIsRouteSavedModalOpen(false)}
                  className="w-full py-4 border-2 border-primary/50 text-primary/50 rounded-md font-bold shadow-xs hover:bg-primary/10 shadow-primary/10 transition-transform active:scale-95"
                >
                  계속 대화하기
                </button>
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
