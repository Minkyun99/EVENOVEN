import type {
  ReviewSummary,
  ReviewDetail,
  ReviewListApiResponse,
  ReviewDetailApiResponse,
  ReviewListPage,
  ReviewPurchase,
  ReviewWaitingTime,
} from "../../types/review";

const getApiBaseUrl = () => {
  const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!apiBaseUrl) {
    throw new Error("NEXT_PUBLIC_API_BASE_URL 환경 변수가 설정되어 있지 않습니다.");
  }
  return apiBaseUrl.replace(/\/$/, "");
};

const normalizeReviewImages = (raw: Record<string, unknown>): string[] => {
  if (Array.isArray(raw.images)) {
    return raw.images.filter((item): item is string => typeof item === "string");
  }

  if (Array.isArray(raw.imageUrls)) {
    return raw.imageUrls.filter((item): item is string => typeof item === "string");
  }

  return [];
};

const normalizeReviewNickname = (raw: Record<string, unknown>): string => {
  const fields = ["nickname", "userNickname", "username"];
  for (const field of fields) {
    const value = raw[field];
    if (typeof value === "string" && value.trim()) {
      return value;
    }
  }
  return "탈퇴한 사용자";
};

const normalizeReviewComment = (raw: Record<string, unknown>): string => {
  if (typeof raw.comment === "string") {
    return raw.comment;
  }
  if (typeof raw.content === "string") {
    return raw.content;
  }
  return "";
};

const normalizeReviewWaitingTime = (value: unknown): ReviewWaitingTime => {
  if (
    value === "UNDER_10_MIN" ||
    value === "UNDER_30_MIN" ||
    value === "OVER_30_MIN" ||
    value === "NO_WAIT"
  ) {
    return value;
  }
  return "NO_WAIT";
};

const normalizeReviewPurchases = (value: unknown): ReviewPurchase[] => {
  if (!Array.isArray(value)) return [];

  return value.map((item) => {
    const raw = item as Record<string, unknown>;
    return {
      name: typeof raw.name === "string" ? raw.name : "",
      price: Number(raw.price ?? 0),
    };
  });
};

const normalizeReviewSummary = (raw: Record<string, unknown>): ReviewSummary => ({
  reviewId: Number(raw.reviewId ?? raw.id ?? 0),
  bakeryId: typeof raw.bakeryId === "string" ? raw.bakeryId : "",
  userId: Number(raw.userId ?? 0),
  nickname: normalizeReviewNickname(raw),
  rating: Number(raw.rating ?? 0),
  comment: normalizeReviewComment(raw),
  createdAt: typeof raw.createdAt === "string" ? raw.createdAt : "",
  updatedAt: typeof raw.updatedAt === "string" ? raw.updatedAt : "",
  images: normalizeReviewImages(raw),
});

const normalizeReviewDetail = (raw: Record<string, unknown>): ReviewDetail => ({
  reviewId: Number(raw.reviewId ?? raw.id ?? 0),
  bakeryId: typeof raw.bakeryId === "string" ? raw.bakeryId : "",
  userId: Number(raw.userId ?? 0),
  nickname: normalizeReviewNickname(raw),
  rating: Number(raw.rating ?? 0),
  content: normalizeReviewComment(raw),
  visitDate: typeof raw.visitDate === "string" ? raw.visitDate : "",
  waitingTime: normalizeReviewWaitingTime(raw.waitingTime),
  purchases: normalizeReviewPurchases(raw.purchases),
  imageUrls: normalizeReviewImages(raw),
  createdAt: typeof raw.createdAt === "string" ? raw.createdAt : "",
  updatedAt: typeof raw.updatedAt === "string" ? raw.updatedAt : "",
});

const extractReviewList = (json: ReviewListApiResponse): ReviewSummary[] => {
  const pageData = json.data as ReviewListPage | undefined;
  const items = Array.isArray(pageData?.content) ? pageData.content : [];
  return items.map((item) => normalizeReviewSummary(item as Record<string, unknown>));
};

export async function getBakeryReviews(bakeryId: string): Promise<ReviewSummary[]> {
  if (!bakeryId) return [];

  const apiBaseUrl = getApiBaseUrl();
  const res = await fetch(
    `${apiBaseUrl}/api/v1/bakeries/${encodeURIComponent(bakeryId)}/reviews`,
    { cache: "no-store" }
  );

  if (!res.ok) {
    console.error("리뷰 조회 실패", { bakeryId, status: res.status });
    return [];
  }

  const json: ReviewListApiResponse = await res.json();

  // 디버그: 원본 응답에 userNickname이 있는지 확인
  const rawContent = (json.data as any)?.content;
  if (Array.isArray(rawContent) && rawContent.length > 0) {
    console.log("[reviews.server] 첫 번째 리뷰 원본 필드:", Object.keys(rawContent[0]));
    console.log("[reviews.server] userNickname 값:", rawContent[0].userNickname);
  }

  return extractReviewList(json);
}

export async function getReviewDetail(reviewId: number): Promise<ReviewDetail | null> {
  if (!reviewId) return null;

  const apiBaseUrl = getApiBaseUrl();
  const res = await fetch(`${apiBaseUrl}/api/v1/reviews/${reviewId}`, {
    cache: "no-store",
  });

  if (res.status === 404) return null;
  if (!res.ok) {
    throw new Error("리뷰 상세 조회 실패");
  }

  const json: ReviewDetailApiResponse = await res.json();
  if (!json.data) return null;
  return normalizeReviewDetail(json.data as Record<string, unknown>);
}
