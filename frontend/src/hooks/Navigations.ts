export const useBakeryNavigation = () => {
  const navigateToBakery = (slug: string, id: string) => {
    const baseUrl =
      import.meta.env.VITE_BAKERY_DETAIL_BASE_URL || "http://localhost:3000";

    const currentPath =
      window.location.pathname +
      window.location.search +
      window.location.hash;

    const normalizedBaseUrl = baseUrl.replace(/\/$/, "");
    const encodedReturnTo = encodeURIComponent(currentPath);
    const encodedSlug = encodeURIComponent(slug);

    const url = `${normalizedBaseUrl}/bakeries/${encodedSlug}/${id}?returnTo=${encodedReturnTo}`;
    window.location.href = url;
  };

  const handleBakeryClick = (bakery: any) => {
    navigateToBakery(bakery.slug, bakery.id || bakery.bakeryId);
  };

  return {
    navigateToBakery,
    handleBakeryClick,
  };
};