import { create } from "zustand";
import { fetchBakeriesByKeyword, fetchSearchSuggestions } from "../app/api/SearchPage";
import type { Bakery } from "../types/SearchPage";

const SEARCH_STATE_KEY = "searchPageState";

const loadStoredState = (): Partial<SearchStore> => {
  if (typeof window === "undefined") return {};
  const persisted = sessionStorage.getItem(SEARCH_STATE_KEY);
  if (!persisted) return {};
  try {
    return JSON.parse(persisted);
  } catch {
    return {};
  }
};

const persistState = (state: Partial<SearchStore>) => {
  if (typeof window === "undefined") return;
  sessionStorage.setItem(SEARCH_STATE_KEY, JSON.stringify(state));
};

const clearPersistedState = () => {
  if (typeof window === "undefined") return;
  sessionStorage.removeItem(SEARCH_STATE_KEY);
};

interface SearchStore {
  searchQuery: string;
  suggestions: string[];
  filteredBakeries: Bakery[];
  selectedBakery: Bakery | null;

  currentPage: number;
  itemsPerPage: number;

  serverPage: number;
  serverTotalPages: number;
  serverTotalElements: number;
  hasNext: boolean;

  isLoadingSuggestions: boolean;
  isLoadingBakeries: boolean;

  setSearchQuery: (value: string) => void;
  setSelectedBakery: (bakery: Bakery | null) => void;
  resetSearch: () => void;

  loadSuggestions: (keyword?: string) => Promise<void>;
  loadBakeries: (keyword?: string, page?: number) => Promise<void>;
  handleSuggestionClick: (keyword: string) => Promise<void>;
  handlePageChange: (page: number) => Promise<void>;
}

export const useSearchStore = create<SearchStore>((set, get) => {
  const stored = loadStoredState();

  const persistCurrentState = () => {
    const state = get();
    persistState({
      searchQuery: state.searchQuery,
      filteredBakeries: state.filteredBakeries,
      currentPage: state.currentPage,
      serverPage: state.serverPage,
      serverTotalPages: state.serverTotalPages,
      serverTotalElements: state.serverTotalElements,
      hasNext: state.hasNext,
    });
  };

  return {
    searchQuery: stored.searchQuery ?? "",
    suggestions: [],
    filteredBakeries: stored.filteredBakeries ?? [],
    selectedBakery: null,

    currentPage: stored.currentPage ?? 1,
    itemsPerPage: 5,

    serverPage: stored.serverPage ?? 0,
    serverTotalPages: stored.serverTotalPages ?? 0,
    serverTotalElements: stored.serverTotalElements ?? 0,
    hasNext: stored.hasNext ?? false,

    isLoadingSuggestions: false,
    isLoadingBakeries: false,

    setSearchQuery: (value) => {
      set({ searchQuery: value });
      persistCurrentState();
    },

    setSelectedBakery: (bakery) => set({ selectedBakery: bakery }),

    resetSearch: () => {
      set({
        searchQuery: "",
        suggestions: [],
        filteredBakeries: [],
        selectedBakery: null,
        currentPage: 1,
        serverPage: 0,
        serverTotalPages: 0,
        serverTotalElements: 0,
        hasNext: false,
        isLoadingSuggestions: false,
        isLoadingBakeries: false,
      });
      clearPersistedState();
    },

    loadSuggestions: async (keyword?: string) => {
      const targetKeyword = (keyword ?? get().searchQuery).trim();

      if (targetKeyword.length < 1) {
        set({ suggestions: [] });
        return;
      }

      try {
        set({ isLoadingSuggestions: true });

        const data = await fetchSearchSuggestions(targetKeyword, 5);

        if (data.success && Array.isArray(data.data)) {
          set({ suggestions: data.data });
        } else {
          set({ suggestions: [] });
        }
      } catch (error) {
        console.error("검색어 추천 요청 실패:", error);
        set({ suggestions: [] });
      } finally {
        set({ isLoadingSuggestions: false });
      }
    },

    loadBakeries: async (keyword?: string, page?: number) => {
      const targetKeyword = (keyword ?? get().searchQuery).trim();
      const targetPage = page ?? 0;
      const size = get().itemsPerPage;

      if (targetKeyword.length < 1) {
        set({
          filteredBakeries: [],
          serverPage: 0,
          serverTotalPages: 0,
          serverTotalElements: 0,
          hasNext: false,
        });
        return;
      }

      try {
        set({ isLoadingBakeries: true });

        const data = await fetchBakeriesByKeyword(targetKeyword, targetPage, size);

        // 백엔드 bakery rating 필드 정규화
        // rating(통합) > userRate > textRate > floatRate 순으로 유효한 값을 사용
        const normalizeBakeryRating = (b: any) => {
          const r =
            b?.rating ??
            b?.userRate ??
            b?.textRate ??
            b?.floatRate ??
            b?.avgRating ??
            b?.averageRating ??
            0;
          return { ...b, rating: Number(r) };
        };

        if (data.success && data.data) {
          set({
            filteredBakeries: (data.data.content ?? []).map(normalizeBakeryRating),
            serverPage: data.data.page ?? 0,
            serverTotalPages: data.data.totalPages ?? 0,
            serverTotalElements: data.data.totalElements ?? 0,
            hasNext: data.data.hasNext ?? false,
            currentPage: (data.data.page ?? 0) + 1,
            suggestions: [],
          });
          persistCurrentState();
        } else {
          set({
            filteredBakeries: [],
            serverPage: 0,
            serverTotalPages: 0,
            serverTotalElements: 0,
            hasNext: false,
          });
        }
      } catch (error) {
        console.error("빵집 검색 요청 실패:", error);
        set({
          filteredBakeries: [],
          serverPage: 0,
          serverTotalPages: 0,
          serverTotalElements: 0,
          hasNext: false,
        });
      } finally {
        set({ isLoadingBakeries: false });
      }
    },

    handleSuggestionClick: async (keyword: string) => {
      set({
        searchQuery: keyword,
        suggestions: [],
      });

      await get().loadBakeries(keyword, 0);
    },

    handlePageChange: async (page: number) => {
      const zeroBasedPage = page - 1;
      await get().loadBakeries(get().searchQuery, zeroBasedPage);
    },
  };
});