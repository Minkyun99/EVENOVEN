import { create } from "zustand";
import { fetchBakeriesByKeyword, fetchSearchSuggestions } from "../app/api/SearchPage";
import type { Bakery } from "../types/SearchPage";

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

export const useSearchStore = create<SearchStore>((set, get) => ({
  searchQuery: "",
  suggestions: [],
  filteredBakeries: [],
  selectedBakery: null,

  currentPage: 1,
  itemsPerPage: 5,

  serverPage: 0,
  serverTotalPages: 0,
  serverTotalElements: 0,
  hasNext: false,

  isLoadingSuggestions: false,
  isLoadingBakeries: false,

  setSearchQuery: (value) => set({ searchQuery: value }),

  setSelectedBakery: (bakery) => set({ selectedBakery: bakery }),

  resetSearch: () =>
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
    }),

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
      console.error("자동완성 조회 실패:", error);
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

      if (data.success && data.data) {
        set({
          filteredBakeries: data.data.content ?? [],
          serverPage: data.data.page ?? 0,
          serverTotalPages: data.data.totalPages ?? 0,
          serverTotalElements: data.data.totalElements ?? 0,
          hasNext: data.data.hasNext ?? false,
          currentPage: (data.data.page ?? 0) + 1,
          suggestions: [],
        });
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
      console.error("빵집 검색 실패:", error);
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
}));