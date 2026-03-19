import { buildBakeryDetailUrl } from "../utils/bakeries";

export const useBakeryNavigation = () => {
  /**
   * 빵집 상세 페이지(Next.js)로 이동합니다.
   * SEO를 위해 slug와 id를 URL에 포함합니다.
   */
  const navigateToBakery = (slug: string, id: number | string) => {
    const baseUrl =
      import.meta.env.VITE_BAKERY_DETAIL_BASE_URL || "http://localhost:3000";

    const currentPath =
      window.location.pathname +
      window.location.search +
      window.location.hash;

    const normalizedBaseUrl = baseUrl.replace(/\/$/, "");
    const encodedReturnTo = encodeURIComponent(currentPath);

    const url = `${normalizedBaseUrl}/bakeries/${slug}/${id}?returnTo=${encodedReturnTo}`;
    window.location.href = url;
  };

  /**
   * @deprecated handleBakeryClick 대신 navigateToBakery 사용을 권장합니다.
   * 기존 코드 호환성을 위해 유지하며, 내부적으로 navigateToBakery를 호출합니다.
   */
  const handleBakeryClick = (bakery: any) => {
    navigateToBakery(bakery.slug, bakery.id);
  };

  return {
    navigateToBakery,
    handleBakeryClick,
  };
};