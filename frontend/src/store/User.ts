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
}

export const useUserStore = create<UserState>((set) => ({
  user: null,
  isAuthLoading: true,

  setUser: (user) => set({ user }),
  setIsAuthLoading: (value) => set({ isAuthLoading: value }),
  clearUser: () => set({ user: null, isAuthLoading: false }),
}));
