import { create } from "zustand";
import type { Bakery } from "../app/types/Bakery";

interface MainPageState {
  activeSection: number;
  randomBakeries: Bakery[];
  isLoginModalOpen: boolean;
  setActiveSection: (section: number) => void;
  setRandomBakeries: (bakeries: Bakery[]) => void;
  setIsLoginModalOpen: (isOpen: boolean) => void;
}

export const useMainPageStore = create<MainPageState>((set) => ({
  activeSection: 0,
  randomBakeries: [],
  isLoginModalOpen: false,

  setActiveSection: (section) => set({ activeSection: section }),
  setRandomBakeries: (bakeries) => set({ randomBakeries: bakeries }),
  setIsLoginModalOpen: (isOpen) => set({ isLoginModalOpen: isOpen }),
}));