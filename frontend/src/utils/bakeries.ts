import type { Bakery } from "../app/types/Bakery";

export const getBakeryId = (bakery: Bakery) => {
  return bakery.id;
};

export const getBakerySlug = (bakery: Bakery) => {
  return bakery.slug || encodeURIComponent(bakery.name);
};

export const getBakeryAddress = (bakery: Bakery) => {
  return bakery.roadAddress || bakery.jibunAddress || "주소 정보 없음";
};

export const getBakeryKeywordList = (bakery: Bakery) => {
  return bakery.keywordDetails ? Object.keys(bakery.keywordDetails) : [];
};

export const getBakeryKeywordText = (bakery: Bakery) => {
  const keywords = getBakeryKeywordList(bakery);
  if (keywords.length === 0) return "대표 메뉴";
  return keywords.slice(0, 2).join(", ");
};

export const getBakeryEmoji = (rawKeyword?: string) => {
  const keyword = rawKeyword ?? "";

  if (keyword.includes("크로와상") || keyword.includes("소금빵")) return "🥐";
  if (keyword.includes("식빵") || keyword.includes("치아바타")) return "🍞";
  if (keyword.includes("타르트") || keyword.includes("에그타르트")) return "🥧";
  if (keyword.includes("단팥빵")) return "🫓";
  if (keyword.includes("카스테라")) return "🧇";
  if (keyword.includes("샌드위치")) return "🥪";
  if (keyword.includes("마카롱")) return "🍪";
  if (keyword.includes("쿠키")) return "🍪";
  return "🥖";
};

export const getBakeryBestWaitMessage = (bakery: Bakery) => {
  if (typeof bakery.waitingPrediction !== "number") {
    return "";
  }

  return `예상 대기 ${bakery.waitingPrediction}분`;
};

export const shuffleAndPickBakeries = (
  bakeries: Bakery[],
  count: number = 3
) => {
  return [...bakeries].sort(() => Math.random() - 0.5).slice(0, count);
};

export const buildBakeryDetailUrl = (
  baseUrl: string,
  bakery: Bakery
) => {
  const currentPath =
    window.location.pathname +
    window.location.search +
    window.location.hash;

  const normalizedBaseUrl = baseUrl.replace(/\/$/, "");
  const encodedReturnTo = encodeURIComponent(currentPath);

  const slug = getBakerySlug(bakery);
  const id = getBakeryId(bakery);

  return `${normalizedBaseUrl}/bakeries/${slug}/${id}?returnTo=${encodedReturnTo}`;
};