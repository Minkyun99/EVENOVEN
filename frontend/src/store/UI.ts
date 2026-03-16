import { create } from "zustand";

interface UIState {
  isModalOpen: boolean;
  isLoginModalOpen: boolean;
  routeName: string;
  savingMessageId: number | null;
  isDistrictDropdownOpen: boolean;

  selectedBakery: any | null;
  isBakeryModalOpen: boolean;
  activeMenu: string | null;

  setIsModalOpen: (value: boolean) => void;
  setIsLoginModalOpen: (value: boolean) => void;
  setRouteName: (value: string) => void;
  setSavingMessageId: (value: number | null) => void;
  setIsDistrictDropdownOpen: (value: boolean) => void;

  setSelectedBakery: (bakery: any | null) => void;
  setIsBakeryModalOpen: (value: boolean) => void;
  setActiveMenu: (value: string | null) => void;

  resetUI: () => void;
}

export const useUIStore = create<UIState>((set) => ({
  isModalOpen: false,
  isLoginModalOpen: false,
  routeName: "",
  savingMessageId: null,
  isDistrictDropdownOpen: false,

  selectedBakery: null,
  isBakeryModalOpen: false,
  activeMenu: null,

  setIsModalOpen: (value) => set({ isModalOpen: value }),
  setIsLoginModalOpen: (value) => set({ isLoginModalOpen: value }),
  setRouteName: (value) => set({ routeName: value }),
  setSavingMessageId: (value) => set({ savingMessageId: value }),
  setIsDistrictDropdownOpen: (value) => set({ isDistrictDropdownOpen: value }),

  setSelectedBakery: (bakery) => set({ selectedBakery: bakery }),
  setIsBakeryModalOpen: (value) => set({ isBakeryModalOpen: value }),
  setActiveMenu: (value) => set({ activeMenu: value }),

  resetUI: () =>
    set({
      isModalOpen: false,
      isLoginModalOpen: false,
      routeName: "",
      savingMessageId: null,
      isDistrictDropdownOpen: false,
      selectedBakery: null,
      isBakeryModalOpen: false,
      activeMenu: null,
    }),
}));