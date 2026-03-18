import { create } from "zustand";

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
    localStorage.removeItem("accessToken");
    localStorage.removeItem("isLoggedIn");
    set({ user: null, isAuthLoading: false });
  },
  syncAuth: () => {
    const hasToken = !!localStorage.getItem("accessToken");
    const isLoggedIn = localStorage.getItem("isLoggedIn") === "true";
    if (hasToken && !isLoggedIn) {
      localStorage.setItem("isLoggedIn", "true");
    } else if (!hasToken && isLoggedIn) {
      localStorage.removeItem("isLoggedIn");
    }
  },
}));
