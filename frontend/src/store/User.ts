import { create } from "zustand";
import { tokenStorage } from "../shared/auth/tokenStorage";

export interface UserInfo {
  id: number;
  username: string;
  nickname?: string;
  email?: string;
}

interface UserState {
  user: UserInfo | null;
  isAuthLoading: boolean;

  setUser: (user: UserInfo | null) => void;
  setIsAuthLoading: (value: boolean) => void;
  clearUser: () => void;
  syncAuth: () => void;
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

  syncAuth: () => {
    const loggedIn = tokenStorage.isLoggedIn();
    if (!loggedIn) {
      set({ user: null });
    }
  },
}));