import { create } from "zustand";
import { tokenStorage } from "../shared/auth/tokenStorage";
import type { UserInfo } from "../app/types/Auth";
import { fetchMe } from "../app/api/Auth";

interface UserState {
  user: UserInfo | null;
  isAuthLoading: boolean;

  setUser: (user: UserInfo | null) => void;
  setIsAuthLoading: (value: boolean) => void;
  clearUser: () => void;
  syncAuth: () => Promise<void>;
}

export const useUserStore = create<UserState>((set) => ({
  user: null,
  isAuthLoading: true,

  setUser: (user) => set({ user }),

  setIsAuthLoading: (value) => set({ isAuthLoading: value }),

  clearUser: () => {
    tokenStorage.clearTokens();
    set({ user: null, isAuthLoading: false });
  },

  syncAuth: async () => {
    const loggedIn = tokenStorage.isLoggedIn();

    if (!loggedIn) {
      set({ user: null, isAuthLoading: false });
      return;
    }

    try {
      const me = await fetchMe();
      set({ user: me, isAuthLoading: false });
    } catch (error) {
      console.error("syncAuth 실패:", error);
      set({ user: null, isAuthLoading: false });
    }
  },
}));