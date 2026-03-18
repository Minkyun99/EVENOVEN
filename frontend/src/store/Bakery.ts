import { create } from "zustand";
import type { Bakery } from "../app/types/Bakery";

interface BakeryState {
  selectedBakery: Bakery | null;
  recommendedBakeries: Bakery[];
  setSelectedBakery: (bakery: Bakery | null) => void;
  setRecommendedBakeries: (bakeries: Bakery[]) => void;
  clearBakeryState: () => void;
}

export const useBakeryStore = create<BakeryState>((set) => ({
  selectedBakery: null,
  recommendedBakeries: [],

  setSelectedBakery: (bakery) => set({ selectedBakery: bakery }),
  setRecommendedBakeries: (bakeries) => set({ recommendedBakeries: bakeries }),
  clearBakeryState: () =>
    set({
      selectedBakery: null,
      recommendedBakeries: [],
    }),
}));