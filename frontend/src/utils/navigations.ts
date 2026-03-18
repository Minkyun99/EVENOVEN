import type { Bakery } from "../app/types/Bakery";
import { buildBakeryDetailUrl } from "./bakeries";

export const goToBakeryDetail = (
  bakery: Bakery,
  options?: {
    index?: number;
    baseUrl?: string;
    onBeforeNavigate?: (bakery: Bakery) => void;
  }
) => {
  const baseUrl =
    options?.baseUrl ||
    import.meta.env.VITE_BAKERY_DETAIL_BASE_URL ||
    "http://localhost:3000";

  if (options?.onBeforeNavigate) {
    options.onBeforeNavigate(bakery);
  }

  const url = buildBakeryDetailUrl(baseUrl, bakery, options?.index);
  window.location.href = url;
};