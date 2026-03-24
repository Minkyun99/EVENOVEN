// src/app/pages/MyMapPage.tsx

import { useNavigate } from "react-router";
import {
  motion,
  AnimatePresence,
  useAnimation,
  useMotionValue,
  useTransform,
} from "motion/react";
import { useState, useEffect, useRef, useCallback } from "react";
import { useUserStore } from "../../store/User";
import { getMyRoutes, getUserRoutes, getRouteDetail, deleteRouteAPI, updateRoute } from "../api/Route";
import { apiFetchWithAuth } from "../../shared/auth/apiFetchWithAuth";
import { tokenStorage } from "../../shared/auth/tokenStorage";
import Header from "../components/Header";
import { getBakeryEmoji } from "../../utils/bakeries";
import KakaoMap from "../components/KakaoMap";
import { useBakeryNavigation } from "../../hooks/Navigations";

import { getRandomBreadIcon } from "../../utils/breadAssets";
import { getDisplayNickname } from "../../utils/profileCard";

import type { Bakery } from "../types/Bakery";
import type { RouteItem as Route } from "../types/Route";
import type { UserInfo } from "../types/Auth";

type User = UserInfo;

const mockUser: User = {
    userId: 1,
    nickname: "달달한 단팥빵",
};

const otherUsers: User[] = [
    { userId: 2, nickname: "부드러운 식빵" },
    { userId: 3, nickname: "바삭한 크로와상" },
    { userId: 4, nickname: "달콤한 타르트" },
    { userId: 5, nickname: "촉촉한 타르트" },
    { userId: 6, nickname: "쌉싸름한 초코바게트" },
    { userId: 7, nickname: "눅눅한 붕어빵" },
    { userId: 8, nickname: "달달한 카야바게트" },
    { userId: 9, nickname: "쫄깃한 식빵" },
    { userId: 10, nickname: "쫄깃한 찹쌀도넛" },
];

const userRoutesMap: Record<string | number, Route[]> = {
    2: [
        {
            id: 101,
            title: "빵순이의 홍대 투어",
            description: "홍대 근처 핫한 빵집들을 모아봤어요! 🥖",
            date: "2026.03.01",
            isPublic: true,
            bakeries: [
                { id: "33333333-3333-4333-8333-333333333333", name: "르뺑", slug: "lepain", roadAddress: "서울시 마포구 홍대입구 123", category: "바게트", rating: 4.6, latitude: 37.5563, longitude: 126.9236 },
                { id: "33333333-3333-4333-8333-333333333334", name: "홍대 크로와상", slug: "hongdae-croissant", roadAddress: "서울시 마포구 서교동 456", category: "크로와상", rating: 4.8, latitude: 37.5543, longitude: 126.9256 },
            ]
        },
        {
            id: 102,
            title: "마포구 빵지순례",
            description: "마포구에서 발견한 숨겨진 빵집들 🥐",
            date: "2026.02.15",
            isPublic: true,
            bakeries: [
                { id: "33333333-3333-4333-8333-333333333335", name: "마포 베이커리", slug: "mapo-bakery", roadAddress: "서울시 마포구 공덕동 789", category: "식빵", rating: 4.3, latitude: 37.5447, longitude: 126.9506 },
            ]
        },
    ],
    3: [
        {
            id: 201,
            title: "밀가루러버의 강북 탐방",
            description: "강북에서 찾은 보석같은 빵집들 🥨",
            date: "2026.02.28",
            isPublic: true,
            bakeries: [
                { id: "33333333-3333-4333-8333-333333333336", name: "삼청동 베이커리", slug: "samcheong-bakery", roadAddress: "서울시 종로구 삼청동 123", category: "스콘", rating: 4.9, latitude: 37.5849, longitude: 126.9819 },
                { id: "33333333-3333-4333-8333-333333333337", name: "북촌 브레드", slug: "bukchon-bread", roadAddress: "서울시 종로구 북촌로 456", category: "식빵", rating: 4.5, latitude: 37.5819, longitude: 126.9839 },
                { id: "33333333-3333-4333-8333-333333333338", name: "경복궁 옆 카페", slug: "gyeongbokgung-cafe", roadAddress: "서울시 종로구 사직로 789", category: "타르트", rating: 4.7, latitude: 37.5799, longitude: 126.9769 },
            ]
        },
    ],
};

const mockRoutes: Route[] = [
    {
        id: 1,
        title: "성수동 빵지순례",
        description: "성수동의 핫한 빵집들을 모아봤어요! 🥐",
        date: "2026.02.24",
        isPublic: true,
        bakeries: [
            { id: "33333333-3333-4333-8333-333333333331", name: "어니언 성수", slug: "onion-seongsu", roadAddress: "서울시 성동구 성수동 123", category: "팡도르", rating: 4.5, latitude: 37.5447, longitude: 127.0567 },
            { id: "33333333-3333-4333-8333-333333333332", name: "밀도", slug: "meal-do", roadAddress: "서울시 성동구 성수동 456", category: "식빵", rating: 4.7, latitude: 37.5487, longitude: 127.0467 },
            { id: "33333333-3333-4333-8333-333333333333", name: "슈밤", slug: "shubam", roadAddress: "서울시 성동구 성수동1가 685-458", category: "에그타르트", rating: 4.9, latitude: 37.5480, longitude: 127.0444 },
            { id: "33333333-3333-4333-8333-333333333334", name: "키베이커리", slug: "key-bakery", roadAddress: "서울시 성동구 성수동1가 656-93", category: "에그타르트", rating: 4.5, latitude: 37.5407, longitude: 127.0407 },
        ]
    },
    {
        id: 2,
        title: "강남역 달콤한 오후",
        description: "당 충전이 필요할 때 가기 좋은 곳들 🧁",
        date: "2026.02.20",
        isPublic: false,
        bakeries: [
            { id: "33333333-3333-4333-8333-333333333335", name: "달콤한 아침 베이커리", slug: "sweet-morning", roadAddress: "서울시 강남구 테헤란로 123", category: "크로와상", rating: 4.8, latitude: 37.4979, longitude: 127.0276 },
            { id: "33333333-3333-4333-8333-333333333336", name: "타르트 타임", slug: "tarte-time", roadAddress: "서울시 강남구 역삼동 456", category: "에그타르트", rating: 4.6, latitude: 37.5009, longitude: 127.0306 },
        ]
    }
];

declare global {
    interface Window { kakao: any; }
}

// ─── 드래그 재정렬 훅 ─────────────────────────────────────────────────────────
function useDragReorder<T>(
    items: T[],
    setItems: (items: T[]) => void,
    listRef: React.RefObject<HTMLDivElement | null>,
) {
    const draggingIndex = useRef<number | null>(null);
    const dragOverIndex = useRef<number | null>(null);
    const startY = useRef(0);
    const isDragging = useRef(false);

    const [dragState, setDragState] = useState<{ index: number; offsetY: number } | null>(null);

    const handlePointerDown = useCallback((e: React.PointerEvent, index: number) => {
        e.preventDefault();
        e.stopPropagation();
        draggingIndex.current = index;
        dragOverIndex.current = index;
        startY.current = e.clientY;
        isDragging.current = false;
        setDragState({ index, offsetY: 0 });

        const onPointerMove = (e: PointerEvent) => {
            if (draggingIndex.current === null) return;
            isDragging.current = true;
            const offsetY = e.clientY - startY.current;
            setDragState({ index: draggingIndex.current, offsetY });
            if (!listRef.current) return;
            const children = Array.from(listRef.current.children) as HTMLElement[];
            const itemHeight = children[0]?.offsetHeight ?? 80;
            const newOver = Math.max(0, Math.min(items.length - 1, draggingIndex.current + Math.round(offsetY / itemHeight)));
            if (newOver !== dragOverIndex.current) {
                dragOverIndex.current = newOver;
                const next = [...items];
                const [moved] = next.splice(draggingIndex.current, 1);
                next.splice(newOver, 0, moved);
                draggingIndex.current = newOver;
                startY.current = e.clientY - (offsetY - Math.round(offsetY / itemHeight) * itemHeight);
                setItems(next);
                setDragState({ index: newOver, offsetY: 0 });
            }
        };

        const onPointerUp = () => {
            draggingIndex.current = null;
            dragOverIndex.current = null;
            isDragging.current = false;
            setDragState(null);
            window.removeEventListener("pointermove", onPointerMove);
            window.removeEventListener("pointerup", onPointerUp);
        };

        window.addEventListener("pointermove", onPointerMove);
        window.addEventListener("pointerup", onPointerUp);
    }, [items, setItems, listRef]);

    return { handlePointerDown, dragState };
}

// ─── 빵집 카드 (바텀시트용) ───────────────────────────────────────────────────
function BakeryItem({
    bakery, isSelected, isOtherUser, isDragging, offsetY, onPointerDown, onDelete,
}: {
    bakery: Bakery; isSelected: boolean; isOtherUser: boolean;
    isDragging: boolean; offsetY: number;
    onPointerDown: (e: React.PointerEvent) => void;
    onDelete?: () => void;
}) {
    const { navigateToBakery } = useBakeryNavigation();

    return (
        <div
            style={{
                transform: isDragging ? `translateY(${offsetY}px)` : undefined,
                zIndex: isDragging ? 50 : undefined,
                position: "relative",
                transition: isDragging ? "none" : "transform 0.15s ease",
            }}
            className={`flex items-center rounded-lg border-2 bg-white select-none ${isDragging ? "border-primary shadow-xl scale-[1.03]"
                : isSelected ? "border-primary bg-primary/10"
                    : "border-primary/10"
                }`}
        >
            {!isOtherUser && (
                <div
                    onPointerDown={onPointerDown}
                    className="flex flex-col items-center justify-center gap-[4px] px-4 self-stretch cursor-grab active:cursor-grabbing touch-none shrink-0"
                >
                    <span className="w-[18px] h-[2.5px] rounded-full bg-primary/40 block" />
                    <span className="w-[18px] h-[2.5px] rounded-full bg-primary/40 block" />
                    <span className="w-[18px] h-[2.5px] rounded-full bg-primary/40 block" />
                </div>
            )}
            <div
                className="flex-1 flex items-start justify-between p-4 cursor-pointer"
                onClick={() => navigateToBakery(bakery.slug, bakery.id)}
            >
                <div className="flex gap-4">
                    <div className="w-12 h-12 bg-primary/10 rounded-lg flex items-center justify-center text-2xl shrink-0">
                        {getBakeryEmoji(bakery.category)}
                    </div>
                    <div>
                        <h4 className="font-bold text-primary">{bakery.name}</h4>
                        <div className="text-sm text-primary/60 mt-1">{bakery.roadAddress}</div>
                    </div>
                </div>
                <div className="flex items-center gap-1 text-primary ml-4 shrink-0">★ {bakery.rating}</div>
            </div>
            {/* 삭제 버튼 */}
            {!isOtherUser && onDelete && (
                <motion.button
                    whileHover={{ scale: 1.15 }}
                    whileTap={{ scale: 0.9 }}
                    onClick={(e) => { e.stopPropagation(); onDelete(); }}
                    className="pr-4 text-primary/20 hover:text-red-400 transition-colors shrink-0"
                >
                    <span className="text-sm">✕</span>
                </motion.button>
            )}
        </div>
    );
}
// ─── 메인 페이지 ──────────────────────────────────────────────────────────────
export default function MyMapPage() {
    const navigate = useNavigate();
    const user = useUserStore((state) => state.user);
    const clearUser = useUserStore((state) => state.clearUser);
    const searchRef = useRef<HTMLDivElement>(null);
    const bakeryListRef = useRef<HTMLDivElement>(null);

    const [allRoutes, setAllRoutes] = useState<Route[]>([]);
    const [selectedRoute, setSelectedRoute] = useState<Route | null>(null);
    const [orderedBakeries, setOrderedBakeries] = useState<Bakery[]>([]);
    const [selectedBakery, setSelectedBakery] = useState<Bakery | null>(null);
    const [isMenuOpen, setIsMenuOpen] = useState(false);
    const menuRef = useRef<HTMLDivElement>(null);
    const [isModalOpen, setIsModalOpen] = useState(false);

    const [isOtherUser, setIsOtherUser] = useState(false);
    const [viewedUser, setViewedUser] = useState<User>(user ?? mockUser);
    const [searchUserQuery, setSearchUserQuery] = useState("");
    const [foundUsers, setFoundUsers] = useState<User[]>([]);
    const [searchSubmitted, setSearchSubmitted] = useState(false);
    const [currentPage, setCurrentPage] = useState(1);
    const ROUTES_PER_PAGE = 5;

    // 바텀시트 빵집 검색
    const [isBakerySearchOpen, setIsBakerySearchOpen] = useState(false);
    const [bakerySearchQuery, setBakerySearchQuery] = useState("");
    const bakerySearchRef = useRef<HTMLDivElement>(null);

    // 검색 가능한 전체 빵집 풀 (실제로는 API, 여기선 mock)
    const allBakeryPool: Bakery[] = [
        { id: "33333333-3333-4333-8333-333333333311", name: "성심당", slug: "sungsimdang", roadAddress: "대전시 중구 은행동", category: "크로와상", rating: 4.9, latitude: 36.3279, longitude: 127.4271 },
        { id: "33333333-3333-4333-8333-333333333312", name: "뚜레쥬르 강남", slug: "tous-les-jours-gangnam", roadAddress: "서울시 강남구 역삼동", category: "식빵", rating: 4.2, latitude: 37.5000, longitude: 127.0274 },
        { id: "33333333-3333-4333-8333-333333333313", name: "파리바게뜨 홍대", slug: "paris-baguette-hongdae", roadAddress: "서울시 마포구 서교동", category: "단팥빵", rating: 4.1, latitude: 37.5563, longitude: 126.9236 },
        { id: "33333333-3333-4333-8333-333333333314", name: "브레드피트", slug: "bread-pitt", roadAddress: "서울시 성동구 성수동", category: "소금빵", rating: 4.8, latitude: 37.5440, longitude: 127.0557 },
        { id: "33333333-3333-4333-8333-333333333315", name: "오월의 종", slug: "may-bell", roadAddress: "서울시 종로구 계동", category: "타르트", rating: 4.7, latitude: 37.5803, longitude: 126.9852 },
        { id: "33333333-3333-4333-8333-333333333316", name: "라뺑", slug: "le-pain", roadAddress: "서울시 용산구 이태원동", category: "바게트", rating: 4.5, latitude: 37.5344, longitude: 126.9943 },
        { id: "33333333-3333-4333-8333-333333333317", name: "밀탑", slug: "mealtop", roadAddress: "서울시 서대문구 연희동", category: "카스테라", rating: 4.3, latitude: 37.5722, longitude: 126.9306 },
        { id: "33333333-3333-4333-8333-333333333318", name: "오봉빵집", slug: "obong-bakery", roadAddress: "서울시 마포구 합정동", category: "소금빵", rating: 4.6, latitude: 37.5494, longitude: 126.9138 },
    ];

    useEffect(() => {
        if (isOtherUser) return;
        setViewedUser(user ?? mockUser);
    }, [user, isOtherUser]);

    const controls = useAnimation();
    const dragY = useMotionValue(0);

    const ITEM_HEIGHT = 100;
    const HANDLE_HEIGHT = 48;
    const DEFAULT_VISIBLE_ITEMS = 3;

    const getSheetHeights = () => {
        if (!selectedRoute) return { default: 0, max: 0, min: 100 };
        const count = orderedBakeries.length;
        const screenHeight = window.innerHeight;
        const defaultH = ITEM_HEIGHT * Math.min(count, DEFAULT_VISIBLE_ITEMS) + HANDLE_HEIGHT;
        const maxH = Math.min(screenHeight * 0.85, ITEM_HEIGHT * count + HANDLE_HEIGHT);
        const minH = HANDLE_HEIGHT + 100;
        return { default: defaultH, max: maxH, min: minH };
    };

    const heights = getSheetHeights();

    const contentHeight = useTransform(dragY, (y) =>
        Math.max(0, heights.default - y - HANDLE_HEIGHT)
    );

    const { handlePointerDown, dragState } = useDragReorder(orderedBakeries, setOrderedBakeries, bakeryListRef);

    useEffect(() => {
        const loadInitialRoutes = async () => {
            try {
                const routes = await getMyRoutes();
                setAllRoutes(routes);
            } catch (err) {
                console.error("루트 불러오기 실패:", err);
            }
        };
        loadInitialRoutes();
    }, []);

    const lastRouteId = useRef<number | string | null>(null);
    useEffect(() => {
        if (selectedRoute && selectedRoute.id !== lastRouteId.current) {
            lastRouteId.current = selectedRoute.id;
            setOrderedBakeries([...selectedRoute.bakeries] as any);
            controls.set({ y: 0 });
            dragY.set(0);
        }
    }, [selectedRoute]);

    // ─── 편집 변경사항 저장 (Persistence) ───────────────────────────────────────
    useEffect(() => {
        if (selectedRoute && !isOtherUser && orderedBakeries.length > 0) {
            const updatedRoutes = allRoutes.map(route => 
                String(route.id) === String(selectedRoute.id) 
                ? { ...route, bakeries: orderedBakeries } 
                : route
            );
            setAllRoutes(updatedRoutes as any);
            
            const bakeryIds = orderedBakeries.map(b => b.id);
            updateRoute(selectedRoute.id, { bakeryIds }).catch(err => {
                console.error("루트 빵집 수정 실패:", err);
            });
        }
    }, [orderedBakeries]);

    useEffect(() => {
        const handleClickOutside = (e: MouseEvent) => {
            if (searchRef.current && !searchRef.current.contains(e.target as Node)) {
                setFoundUsers([]);
                setSearchSubmitted(false);
            }
            if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
                setIsMenuOpen(false);
            }
        };
        document.addEventListener("mousedown", handleClickOutside);
        return () => document.removeEventListener("mousedown", handleClickOutside);
    }, []);

    const handleUserSearch = (query: string) => {
        setSearchUserQuery(query);
        setSearchSubmitted(false);
        if (!query.trim()) { setFoundUsers([]); return; }
        setFoundUsers(otherUsers.filter(u => u.nickname?.toLowerCase().includes(query.toLowerCase())));
    };

    const handleSearchSubmit = () => {
        if (!searchUserQuery.trim()) return;
        setFoundUsers(otherUsers.filter(u => u.nickname?.toLowerCase().includes(searchUserQuery.toLowerCase())));
        setSearchSubmitted(true);
    };

    // 바텀시트 빵집 삭제
    const handleDeleteBakery = (bakeryId: string) => {
        setOrderedBakeries(prev => prev.filter(b => b.id !== bakeryId));
    };

    // 바텀시트 빵집 추가
    const handleAddBakery = (bakery: Bakery) => {
        if (orderedBakeries.some(b => b.id === bakery.id)) return;
        setOrderedBakeries(prev => [...prev, bakery]);
        setBakerySearchQuery("");
        setIsBakerySearchOpen(false);
    };

    // 빵집 검색 외부 클릭 닫기
    useEffect(() => {
        const handleClickOutside = (e: MouseEvent) => {
            if (bakerySearchRef.current && !bakerySearchRef.current.contains(e.target as Node)) {
                setIsBakerySearchOpen(false);
                setBakerySearchQuery("");
            }
        };
        document.addEventListener("mousedown", handleClickOutside);
        return () => document.removeEventListener("mousedown", handleClickOutside);
    }, []);

    const handleViewUser = async (user: UserInfo) => {
        setViewedUser(user);
        setIsOtherUser(user.userId !== mockUser.userId);
        setSearchUserQuery("");
        setFoundUsers([]);
        setSearchSubmitted(false);
        setCurrentPage(1);

        try {
            if (user.userId !== mockUser.userId) {
                const routes = await getUserRoutes(user.userId);
                setAllRoutes(routes);
            } else {
                const routes = await getMyRoutes();
                setAllRoutes(routes);
            }
        } catch (err) {
            console.error("유저 루트 조회 실패:", err);
            setAllRoutes([]);
        }
    };

    const toggleVisibility = async (routeId: number | string) => {
        if (isOtherUser) return;
        const target = allRoutes.find(r => r.id === routeId);
        if (!target) return;
        
        try {
            await updateRoute(routeId, { isPublic: !target.isPublic });
            const updated = allRoutes.map(r => r.id === routeId ? { ...r, isPublic: !r.isPublic } : r);
            setAllRoutes(updated);
        } catch (err) {
            console.error("루트 공개 여부 변경 실패:", err);
            alert("변경에 실패했습니다.");
        }
    };

    const activeRoutes = isOtherUser ? allRoutes.filter(r => r.isPublic) : allRoutes;
    const profileAvatar = getRandomBreadIcon(viewedUser.userId ?? user?.userId ?? 1);
    const profileNickname = isOtherUser
        ? getDisplayNickname(viewedUser.nickname)
        : getDisplayNickname(user?.nickname ?? viewedUser.nickname);

    const handleBackToList = () => {
        setSelectedRoute(null);
        setSelectedBakery(null);
        controls.set({ y: 0 });
    };

    const moveToLogin = useCallback(() => {
        const currentPath = window.location.pathname + window.location.search;
        sessionStorage.setItem("loginRedirect", currentPath);
        navigate(`/login?redirect=${encodeURIComponent(currentPath)}`, {
            replace: true,
        });
    }, [navigate]);

    const handleLogout = async () => {
        const confirmed = window.confirm("로그아웃 하시겠습니까?");
        if (!confirmed) return;

        try {
            const response = await apiFetchWithAuth("/api/v1/auth/logout", { method: "POST" });
            if (response.status === 401) {
                clearUser();
                moveToLogin();
                return;
            }
            if (!response.ok) throw new Error("로그아웃 실패");
            
            clearUser();
            sessionStorage.removeItem("loginRedirect");
            setIsMenuOpen(false);
            alert("로그아웃 되었습니다.");
            navigate("/login", { replace: true });
        } catch (error) {
            console.error("로그아웃 실패:", error);
            alert("로그아웃 처리 중 오류가 발생했습니다.");
        }
    };

    const handleWithdraw = async () => {
        const confirmed = window.confirm("정말 탈퇴하시겠습니까?\n탈퇴 후 계정을 되돌릴 수 없습니다.");
        if (!confirmed) return;

        try {
            const response = await apiFetchWithAuth("/api/v1/users/me", { method: "DELETE" });
            if (response.status === 401 || response.status === 404) {
                clearUser();
                moveToLogin();
                return;
            }
            if (!response.ok) throw new Error("회원 탈퇴 실패");
            
            clearUser();
            sessionStorage.removeItem("loginRedirect");
            setIsMenuOpen(false);
            alert("회원 탈퇴가 완료되었습니다.");
            navigate("/login", { replace: true });
        } catch (error) {
            console.error("회원 탈퇴 실패:", error);
            alert("회원 탈퇴 처리 중 오류가 발생했습니다.");
        }
    };

    const handleDeleteRoute = async (e: React.MouseEvent, routeId: number | string) => {
        e.stopPropagation();
        if (confirm("이 루트를 삭제하시겠습니까?")) {
            try {
                await deleteRouteAPI(routeId);
                setAllRoutes(allRoutes.filter(r => String(r.id) !== String(routeId)));
            } catch (err) {
                console.error("루트 삭제 실패:", err);
                alert("루트 삭제에 실패했습니다.");
            }
        }
    };

    const handleSheetDragEnd = (event: any, info: any) => {
        const velocityThreshold = 400;
        const transition = { type: "spring", stiffness: 500, damping: 45, mass: 1 };
        const expandedY = -(heights.max - heights.default);
        const defaultY = 0;
        const collapsedY = heights.default - heights.min;
        const currentY = dragY.get();
        const velocity = info.velocity.y;
        let destination = defaultY;
        if (currentY < (expandedY + defaultY) / 2 || (velocity < -velocityThreshold && currentY < defaultY)) destination = expandedY;
        else if (currentY > (collapsedY + defaultY) / 2 || (velocity > velocityThreshold && currentY > defaultY)) destination = collapsedY;
        controls.start({ y: destination, transition: transition as any });
    };

    // 페이지네이션 계산
    const totalPages = Math.ceil(activeRoutes.length / ROUTES_PER_PAGE);
    const pagedRoutes = activeRoutes.slice((currentPage - 1) * ROUTES_PER_PAGE, currentPage * ROUTES_PER_PAGE);

    return (
        <div className="min-h-screen bg-transparent flex flex-col">
            <Header title="나의 지도" onBack={selectedRoute ? handleBackToList : () => navigate("/")} />

            <div className="flex-1 overflow-hidden flex flex-col">
                <AnimatePresence mode="wait">
                    {!selectedRoute ? (
                        <motion.div
                            key="list"
                            initial={{ x: -20, opacity: 0 }}
                            animate={{ x: 0, opacity: 1 }}
                            exit={{ x: -20, opacity: 0 }}
                            className="flex-1 overflow-y-auto p-6"
                        >
                            <div className="max-w-4xl mx-auto">

                                {/* ── 유저 검색 바 ── */}
                                <div ref={searchRef} className="relative mb-5">
                                    <div className="flex items-center bg-white backdrop-blur-sm border-2 border-primary/20 rounded-lg px-4 py-2">
                                        <span className="text-lg mr-2">🔍︎</span>
                                        <input
                                            type="text"
                                            value={searchUserQuery}
                                            onChange={(e) => handleUserSearch(e.target.value)}
                                            onKeyDown={(e) => e.key === "Enter" && handleSearchSubmit()}
                                            placeholder="다른 유저의 빵집 지도를 검색해보세요!"
                                            className="flex-1 bg-transparent outline-none text-primary placeholder:text-primary/50"
                                        />
                                        {searchUserQuery && (
                                            <button
                                                onClick={() => { setSearchUserQuery(""); setFoundUsers([]); setSearchSubmitted(false); }}
                                                className="text-primary/40 hover:text-primary"
                                            >✕</button>
                                        )}
                                        {isOtherUser && (
                                            <motion.button
                                                whileHover={{ scale: 1.1 }}
                                                whileTap={{ scale: 0.9 }}
                                                onClick={() => handleViewUser(mockUser)}
                                                className="p-1 bg-transparent text-primary/40 hover:text-primary transition-colors ml-1"
                                            >
                                                <span className="text-xl font-bold">↺</span>
                                            </motion.button>
                                        )}
                                    </div>

                                    <AnimatePresence>
                                        {searchUserQuery.trim() && (foundUsers.length > 0 || searchSubmitted) && (
                                            <motion.div
                                                initial={{ opacity: 0, y: -10 }}
                                                animate={{ opacity: 1, y: 0 }}
                                                exit={{ opacity: 0, y: -10 }}
                                                className="absolute top-full left-0 right-0 mt-2 bg-white backdrop-blur-md border-2 border-primary/50 rounded-md shadow-md z-30 overflow-hidden"
                                            >
                                                {foundUsers.length > 0 ? foundUsers.map(user => (
                                                    <button
                                                        key={user.userId}
                                                        onClick={() => handleViewUser(user)}
                                                        className="w-full flex items-center gap-3 p-4 hover:bg-primary/5 transition-colors border-b border-primary/40 last:border-none"
                                                    >
                                                        <div className="w-10 h-10 bg-white border border-primary/20 rounded-full flex items-center justify-center p-1 overflow-hidden shrink-0">
                                                            <img
                                                                src={getRandomBreadIcon(user.userId ?? 1)}
                                                                alt="avatar"
                                                                className="w-full h-full object-contain"
                                                            />
                                                        </div>
                                                        <span className="text-primary">{user.nickname}</span>
                                                    </button>
                                                )) : (
                                                    <div className="p-4 text-center text-primary/50 text-sm">
                                                        해당 유저가 존재하지 않습니다.
                                                    </div>
                                                )}
                                            </motion.div>
                                        )}
                                    </AnimatePresence>
                                </div>

                                {/* ── 프로필 카드 ── */}
                                <motion.div
                                    initial={{ y: -20, opacity: 0 }}
                                    animate={{ y: 0, opacity: 1 }}
                                    onClick={() => navigate("/profile")}
                                    className="bg-white backdrop-blur-sm rounded-lg p-5 border-2 border-primary/50 mb-8 relative overflow-hidden cursor-pointer hover:bg-primary/5 transition-colors group"
                                >
                                    <div className="flex items-center gap-5">
                                        <div className="w-20 h-20 bg-white border-2 border-primary/20 rounded-full flex items-center justify-center p-2 overflow-hidden shrink-0">
                                            <img
                                                src={profileAvatar}
                                                alt="avatar"
                                                className="w-full h-full object-contain"
                                            />
                                        </div>
                                        <div className="flex-1">
                                            <h3 className="text-2xl font-bold text-primary">{profileNickname}</h3>
                                        </div>
                                        {!isOtherUser && (
                                            <div className="flex items-center gap-4">
                                                <div 
                                                    className="text-right flex flex-col items-center hover:opacity-80 transition-opacity" 
                                                    onClick={(e) => { e.stopPropagation(); navigate("/profile"); }}
                                                >
                                                    <div className="text-xs font-bold text-primary mb-1">내 루트</div>
                                                    <div className="text-xl font-black text-primary">{activeRoutes.length}</div>
                                                </div>
                                            </div>
                                        )}
                                    </div>
                                </motion.div>

                                {/* ── 섹션 타이틀 ── */}
                                {/* <div className="text-center mb-10">
                                    <div className="inline-block relative">
                                        <h2 className="text-3xl font-black text-primary mb-2 tracking-tighter">
                                            {isOtherUser ? `${viewedUser.nickname}님의 지도` : "나의 루트"}
                                        </h2>
                                        <div className="h-0.5 bg-primary/20 w-full rounded-full" />
                                        <p className="text-primary/50 mt-2 tracking-widest text-xs italic">
                                            {isOtherUser ? "공개된 빵집 루트" : "차곡차곡 쌓인 나만의 빵집 코스"}
                                        </p>
                                    </div>
                                </div> */}

                                {/* ── From OVUNI 스타일 루트 목록 ── */}
                                {activeRoutes.length === 0 ? (
                                    <div className="text-center py-20 opacity-40">
                                        <p>{isOtherUser ? "공개된 루트가 없습니다." : "저장된 루트가 없습니다."}</p>
                                    </div>
                                ) : (
                                    <div className="space-y-12 mt-10 pb-6">
                                        {pagedRoutes.map((route, index) => {
                                            const globalIndex = (currentPage - 1) * ROUTES_PER_PAGE + index;
                                            const isEven = index % 2 === 0;
                                            return (
                                                <motion.div
                                                    key={route.id}
                                                    initial={{ x: isEven ? -30 : 30, opacity: 0 }}
                                                    animate={{ x: 0, opacity: 1 }}
                                                    transition={{ duration: 0.6, delay: index * 0.08 }}
                                                    onClick={async () => {
                                                        try {
                                                            const detail = await getRouteDetail(route.id);
                                                            setSelectedRoute(detail);
                                                        } catch (err) {
                                                            console.error("상세 루트 조회 실패:", err);
                                                            setSelectedRoute(route);
                                                        }
                                                    }}
                                                    className={`flex ${!isEven ? "flex-row-reverse text-right" : ""} items-start gap-8 group cursor-pointer px-2`}
                                                >
                                                    <div className="relative w-40 h-40 bg-gray-100 rounded-sm overflow-hidden border border-gray-200 mb-2">
                                                        <KakaoMap
                                                            bakeries={route.bakeries}
                                                            className="w-full h-full"
                                                            showRoute={true}
                                                            hideControls={true}
                                                        />
                                                    </div>

                                                    {/* 오른쪽 정보 영역 */}
                                                    <div className="flex-1 border-b-2 border-dotted border-primary/30 pb-4 min-w-0">
                                                        {/* 제목 + 번호 */}
                                                        <div className={`flex ${!isEven ? "flex-row-reverse" : ""} justify-between items-start mb-1 gap-2`}>
                                                            <h3 className="text-xl font-bold text-primary leading-tight line-clamp-1">
                                                                {route.title}
                                                            </h3>
                                                            <span className="text-lg font-black text-primary/30 shrink-0">
                                                                {String(globalIndex + 1).padStart(2, "0")}
                                                            </span>
                                                        </div>

                                                        {/* 날짜 */}
                                                        <p className="text-primary/70 text-xs italic mb-3">{route.date}</p>

                                                        {/* 빵집 리스트 (최대 10개) */}
                                                        <div className="space-y-[3px] mb-3">
                                                            {route.bakeries.slice(0, 10).map((bakery) => (
                                                                <div
                                                                    key={bakery.id}
                                                                    className={`flex items-center gap-1.5 text-xs text-primary/60 ${!isEven ? "flex-row-reverse" : ""}`}
                                                                >
                                                                    <span className="font-medium truncate">{bakery.name}</span>
                                                                </div>
                                                            ))}
                                                            {route.bakeries.length > 10 && (
                                                                <p className="text-[10px] text-primary/30 italic">
                                                                    +{route.bakeries.length - 10}곳 더 있어요
                                                                </p>
                                                            )}
                                                        </div>

                                                        {/* 하단: 빵집 수 · 공개 뱃지 · 삭제 */}
                                                        <div className={`flex items-center gap-2 ${!isEven ? "flex-row-reverse" : ""}`}>
                                                            <span className="text-[11px] text-primary/70 font-bold">
                                                                빵집 {route.bakeries.length}곳
                                                            </span>
                                                            {!isOtherUser && (
                                                                <>
                                                                    <button
                                                                        onClick={(e) => { e.stopPropagation(); toggleVisibility(route.id); }}
                                                                        className={`text-[10px] px-2 py-0.5 rounded-full border font-medium hover:opacity-70 transition-opacity ${route.isPublic
                                                                            ? "bg-green-50 border-green-400 text-green-600"
                                                                            : "bg-primary/5 border-primary/20 text-primary/40"
                                                                            }`}
                                                                    >
                                                                        {route.isPublic ? "전체 공개" : "나만 보기"}
                                                                    </button>
                                                                    <motion.button
                                                                        whileHover={{ scale: 1.2 }}
                                                                        whileTap={{ scale: 0.9 }}
                                                                        onClick={(e) => handleDeleteRoute(e, route.id)}
                                                                        className="text-primary/25 hover:text-red-400 transition-colors text-xs leading-none"
                                                                    >
                                                                        ✕
                                                                    </motion.button>
                                                                </>
                                                            )}
                                                        </div>
                                                    </div>
                                                </motion.div>
                                            );
                                        })}
                                    </div>
                                )}

                                {/* ── 페이지네이션 ── */}
                                {totalPages > 1 && (
                                    <div className="flex items-center justify-center gap-2 py-8">
                                        <button
                                            onClick={() => setCurrentPage(p => Math.max(1, p - 1))}
                                            disabled={currentPage === 1}
                                            className="w-8 h-8 rounded-lg border-2 border-primary/20 text-primary/40 hover:border-primary hover:text-primary disabled:opacity-20 transition-all text-sm font-bold"
                                        >‹</button>
                                        {Array.from({ length: totalPages }, (_, i) => i + 1).map(page => (
                                            <button
                                                key={page}
                                                onClick={() => setCurrentPage(page)}
                                                className={`w-8 h-8 rounded-lg border-2 text-sm font-bold transition-all ${currentPage === page
                                                    ? "border-primary bg-primary text-white"
                                                    : "border-primary/20 text-primary/40 hover:border-primary hover:text-primary"
                                                    }`}
                                            >{page}</button>
                                        ))}
                                        <button
                                            onClick={() => setCurrentPage(p => Math.min(totalPages, p + 1))}
                                            disabled={currentPage === totalPages}
                                            className="w-8 h-8 rounded-lg border-2 border-primary/20 text-primary/40 hover:border-primary hover:text-primary disabled:opacity-20 transition-all text-sm font-bold"
                                        >›</button>
                                    </div>
                                )}

                                <div className="pb-20" />
                            </div>
                        </motion.div>
                    ) : (
                        <motion.div
                            key="detail"
                            initial={{ opacity: 0 }}
                            animate={{ opacity: 1 }}
                            exit={{ opacity: 0 }}
                            className="flex-1 relative overflow-hidden h-full bg-slate-50"
                        >
                            <KakaoMap
                                bakeries={orderedBakeries as any}
                                className="absolute inset-0 z-10"
                                onMarkerClick={(bakery) => setSelectedBakery(bakery)}
                                showRoute={true}
                            />

                            <motion.div
                                animate={controls}
                                style={{
                                    y: dragY,
                                    height: heights.max,
                                    bottom: -(heights.max - heights.default),
                                }}
                                className="absolute left-0 right-0 bg-white rounded-t-[30px] border-1 border-b-0 border-primary flex flex-col z-20"
                            >
                                <div className="relative flex items-center px-5 flex-shrink-0">
                                    <motion.div
                                        drag="y"
                                        dragConstraints={{ top: 0, bottom: 0 }}
                                        dragElastic={0}
                                        onDrag={(_, info) => {
                                            const next = dragY.get() + info.delta.y;
                                            const min = -(heights.max - heights.default);
                                            const max = heights.default - heights.min;
                                            dragY.set(Math.max(min, Math.min(max, next)));
                                        }}
                                        onDragEnd={handleSheetDragEnd}
                                        className="flex-1 py-5 cursor-grab active:cursor-grabbing z-30 touch-none flex justify-center"
                                    >
                                        <div className="w-12 h-1.5 bg-primary/20 rounded-full" />
                                    </motion.div>

                                    {!isOtherUser && (
                                        <div ref={bakerySearchRef} className="absolute right-4 top-1/2 -translate-y-1/2 z-40">
                                            <motion.button
                                                whileHover={{ scale: 1.1 }}
                                                whileTap={{ scale: 0.9 }}
                                                onClick={() => {
                                                    setIsBakerySearchOpen(v => !v);
                                                    setBakerySearchQuery("");
                                                }}
                                                className="w-6 h-6 mt-2 mr-2 rounded-full hover:bg-primary/10 flex items-center justify-center text-primary transition-colors"
                                                title="빵집 추가"
                                            >
                                                <span className="text-lg font-bold">+</span>
                                            </motion.button>

                                            <AnimatePresence>
                                                {isBakerySearchOpen && (
                                                    <motion.div
                                                        exit={{ opacity: 0, y: 8, scale: 0.95 }}
                                                        transition={{ duration: 0.15 }}
                                                        className="absolute right-0 top-10 w-72 bg-white rounded-2xl shadow-xl border-2 border-primary/20 overflow-hidden z-50"
                                                    >
                                                        {/* 검색 인풋 */}
                                                        <div className="flex items-center gap-2 px-4 py-3 border-b border-primary/10">
                                                            <span className="text-base">🔍︎</span>
                                                            <input
                                                                autoFocus
                                                                type="text"
                                                                value={bakerySearchQuery}
                                                                onChange={(e) => setBakerySearchQuery(e.target.value)}
                                                                placeholder="빵집 이름 검색..."
                                                                className="flex-1 bg-transparent outline-none text-sm text-primary placeholder:text-primary/40"
                                                            />
                                                            {bakerySearchQuery && (
                                                                <button onClick={() => setBakerySearchQuery("")} className="text-primary/30 hover:text-primary text-xs">✕</button>
                                                            )}
                                                        </div>

                                                        {/* 검색 결과 */}
                                                        <div className="max-h-56 overflow-y-auto">
                                                            {(() => {
                                                                const results = allBakeryPool.filter(b =>
                                                                    b.name.toLowerCase().includes(bakerySearchQuery.toLowerCase()) ||
                                                                    b.category?.toLowerCase().includes(bakerySearchQuery.toLowerCase())
                                                                );
                                                                if (!bakerySearchQuery.trim()) {
                                                                    return (
                                                                        <div className="p-4 text-center text-primary/30 text-xs">
                                                                            빵집 이름이나 종류로 검색해보세요
                                                                        </div>
                                                                    );
                                                                }
                                                                if (results.length === 0) {
                                                                    return (
                                                                        <div className="p-4 text-center text-primary/30 text-xs">
                                                                            검색 결과가 없습니다
                                                                        </div>
                                                                    );
                                                                }
                                                                return results.map(bakery => {
                                                                    const alreadyAdded = orderedBakeries.some(b => b.id === bakery.id);
                                                                    return (
                                                                        <button
                                                                            key={bakery.id}
                                                                            onClick={() => !alreadyAdded && handleAddBakery(bakery)}
                                                                            disabled={alreadyAdded}
                                                                            className={`w-full flex items-center gap-3 px-4 py-3 border-b border-primary/5 last:border-none transition-colors text-left ${alreadyAdded
                                                                                ? "opacity-40 cursor-not-allowed"
                                                                                : "hover:bg-primary/5 cursor-pointer"
                                                                                }`}
                                                                        >
                                                                            <span className="text-xl shrink-0">{getBakeryEmoji(bakery.category)}</span>
                                                                            <div className="flex-1 min-w-0">
                                                                                <div className="text-sm font-bold text-primary truncate">{bakery.name}</div>
                                                                                <div className="text-[10px] text-primary/40 truncate">{bakery.roadAddress}</div>
                                                                            </div>
                                                                            <span className={`text-xs shrink-0 font-bold ${alreadyAdded ? "text-primary/30" : "text-primary/50"}`}>
                                                                                {alreadyAdded ? "추가됨" : "+ 추가"}
                                                                            </span>
                                                                        </button>
                                                                    );
                                                                });
                                                            })()}
                                                        </div>
                                                    </motion.div>
                                                )}
                                            </AnimatePresence>
                                        </div>
                                    )}
                                </div>

                                {/* 빵집 목록 */}
                                <motion.div className="px-6 pb-2 overflow-y-auto" style={{ height: contentHeight }}>
                                    <div ref={bakeryListRef} className="flex flex-col gap-3 pb-2">
                                        {orderedBakeries.map((bakery, index) => (
                                            <BakeryItem
                                                key={bakery.id}
                                                bakery={bakery}
                                                isSelected={selectedBakery?.id === bakery.id}
                                                isOtherUser={isOtherUser}
                                                isDragging={dragState?.index === index}
                                                offsetY={dragState?.index === index ? dragState.offsetY : 0}
                                                onPointerDown={(e) => handlePointerDown(e, index)}
                                                onDelete={() => handleDeleteBakery(bakery.id)}
                                            />
                                        ))}
                                    </div>
                                </motion.div>
                            </motion.div>
                        </motion.div>
                    )}
                </AnimatePresence>
            </div>

        </div>
    );
}
