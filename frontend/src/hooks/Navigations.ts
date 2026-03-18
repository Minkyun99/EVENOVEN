import type { Bakery } from "../app/types/Bakery";
import { useBakeryStore } from "../store/Bakery";
import { buildBakeryDetailUrl } from "../utils/bakeries";

export const useBakeryNavigation = () => {
  const setSelectedBakery = useBakeryStore((state) => state.setSelectedBakery);

  const handleBakeryClick = (bakery: Bakery, index?: number) => {
    setSelectedBakery(bakery);

    const baseUrl =
      import.meta.env.VITE_BAKERY_DETAIL_BASE_URL || "http://localhost:3000";

    const url = buildBakeryDetailUrl(baseUrl, bakery, index);
    window.location.href = url;
  };

  return {
    handleBakeryClick,
  };
};