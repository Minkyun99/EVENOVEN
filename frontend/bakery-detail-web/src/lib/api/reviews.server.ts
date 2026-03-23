import type {
  ReviewSummary,
  ReviewDetail,
  ReviewListApiResponse,
  ReviewDetailApiResponse,
  ReviewListPage,
  ReviewPurchase,
  ReviewWaitingTime,
} from "../../types/review";

const mockReviews: ReviewSummary[] = [
  {
    reviewId: 1,
    bakeryId: "550e8400-e29b-41d4-a716-446655440000",
    userId: 12,
    nickname: "바삭한에그타르트",
    rating: 5,
    comment: "빵이 정말 맛있고 매장 분위기도 좋았습니다.",
    createdAt: "2026-03-15T10:00:00",
    updatedAt: "2026-03-15T10:00:00",
    images: [],
  },
  {
    reviewId: 2,
    bakeryId: "550e8400-e29b-41d4-a716-446655440000",
    userId: 15,
    nickname: "빵지순례러",
    rating: 4,
    comment: "대표 메뉴가 특히 훌륭했습니다. 재방문 의사 있어요.",
    createdAt: "2026-03-16T14:00:00",
    updatedAt: "2026-03-16T14:00:00",
    images: [],
  },
];

const mockReviewDetail: ReviewDetail = {
  reviewId: 1,
  bakeryId: "550e8400-e29b-41d4-a716-446655440000",
  userId: 12,
  nickname: "바삭한에그타르트",
  rating: 5,
  content: "빵이 정말 맛있고 매장 분위기도 좋았습니다.",
  visitDate: "2026-03-15",
  waitingTime: "UNDER_10_MIN",
  purchases: [{ name: "소금빵", price: 3500 }],
  imageUrls: [],
  createdAt: "2026-03-15T10:00:00",
  updatedAt: "2026-03-15T10:00:00",
};

function normalizeReviewWaitingTime(value: unknown): ReviewWaitingTime {
  if (
    value === "UNDER_10_MIN" ||
    value === "UNDER_30_MIN" ||
    value === "OVER_30_MIN" ||
    value === "NO_WAIT"
  ) {
    return value;
  }

  return "NO_WAIT";
}

function normalizeReviewPurchases(value: unknown): ReviewPurchase[] {
  if (!Array.isArray(value)) return [];

  return value.map((item) => {
    const raw = item as Record<string, unknown>;
    return {
      name: typeof raw.name === "string" ? raw.name : "",
      price: Number(raw.price ?? 0),
    };
  });
}

function normalizeReviewImages(raw: Record<string, unknown>): string[] {
  if (Array.isArray(raw.images)) {
    return raw.images.filter((item): item is string => typeof item === "string");
  }

  if (Array.isArray(raw.imageUrls)) {
    return raw.imageUrls.filter(
      (item): item is string => typeof item === "string"
    );
  }

  return [];
}

function normalizeReviewNickname(raw: Record<string, unknown>): string {
  if (typeof raw.nickname === "string" && raw.nickname.trim()) {
    return raw.nickname;
  }

  if (typeof raw.userNickname === "string" && raw.userNickname.trim()) {
    return raw.userNickname;
  }

  if (typeof raw.username === "string" && raw.username.trim()) {
    return raw.username;
  }

  return "사용자";
}

function normalizeReviewComment(raw: Record<string, unknown>): string {
  if (typeof raw.comment === "string") {
    return raw.comment;
  }

  if (typeof raw.content === "string") {
    return raw.content;
  }

  return "";
}

function normalizeReviewSummary(raw: Record<string, unknown>): ReviewSummary {
  return {
    reviewId: Number(raw.reviewId ?? raw.id ?? 0),
    bakeryId: typeof raw.bakeryId === "string" ? raw.bakeryId : "",
    userId: Number(raw.userId ?? 0),
    nickname: normalizeReviewNickname(raw),
    rating: Number(raw.rating ?? 0),
    comment: normalizeReviewComment(raw),
    createdAt: typeof raw.createdAt === "string" ? raw.createdAt : "",
    updatedAt: typeof raw.updatedAt === "string" ? raw.updatedAt : "",
    images: normalizeReviewImages(raw),
  };
}

function normalizeReviewDetail(raw: Record<string, unknown>): ReviewDetail {
  return {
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
  };
}

function extractReviewList(json: ReviewListApiResponse): ReviewSummary[] {
  const pageData = json.data as ReviewListPage | undefined;
  const items = Array.isArray(pageData?.content) ? pageData.content : [];
  return items.map((item) =>
    normalizeReviewSummary(item as Record<string, unknown>)
  );
}

export async function getBakeryReviews(
  bakeryId: string
): Promise<ReviewSummary[]> {
  if (!bakeryId || bakeryId === "undefined") {
    console.error("[getBakeryReviews] invalid bakeryId", { bakeryId });
    return [];
  }

  const useMock = process.env.NEXT_PUBLIC_USE_MOCK === "true";

  if (useMock) {
    return mockReviews;
  }

  const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!apiBaseUrl) {
    console.error("[getBakeryReviews] NEXT_PUBLIC_API_BASE_URL이 설정되지 않았습니다.");
    return [];
  }

  try {
    const res = await fetch(
      `${apiBaseUrl}/api/v1/bakeries/${encodeURIComponent(bakeryId)}/reviews`,
      {
        next: { revalidate: 60 },
      }
    );

    if (!res.ok) {
      const text = await res.text().catch(() => "");
      console.error("[getBakeryReviews] 리뷰 목록 조회 실패", {
        bakeryId,
        status: res.status,
        statusText: res.statusText,
        bodyPreview: text.slice(0, 300),
      });
      return [];
    }

    const text = await res.text();

    if (!text) {
      console.error("[getBakeryReviews] 응답 body 없음", { bakeryId });
      return [];
    }

    let json: ReviewListApiResponse;
    try {
      json = JSON.parse(text) as ReviewListApiResponse;
    } catch (error) {
      console.error("[getBakeryReviews] JSON 파싱 실패", {
        bakeryId,
        textPreview: text.slice(0, 300),
        error,
      });
      return [];
    }

    return extractReviewList(json);
  } catch (error) {
    console.error("[getBakeryReviews] fetch 예외", {
      bakeryId,
      error,
    });
    return [];
  }
}

export async function getReviewDetail(
  reviewId: number
): Promise<ReviewDetail | null> {
  const useMock = process.env.NEXT_PUBLIC_USE_MOCK === "true";

  if (useMock) {
    return mockReviewDetail.reviewId === reviewId ? mockReviewDetail : null;
  }

  const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!apiBaseUrl) {
    throw new Error("NEXT_PUBLIC_API_BASE_URL이 설정되지 않았습니다.");
  }

  const res = await fetch(`${apiBaseUrl}/api/v1/reviews/${reviewId}`, {
    cache: "no-store",
  });

  if (res.status === 404) {
    return null;
  }

  if (!res.ok) {
    throw new Error("리뷰 상세 조회 실패");
  }

  const json: ReviewDetailApiResponse = await res.json();

  if (!json.data || typeof json.data !== "object") {
    return null;
  }

  return normalizeReviewDetail(json.data as Record<string, unknown>);
}