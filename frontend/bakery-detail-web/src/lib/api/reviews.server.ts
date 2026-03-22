import type {
  ReviewSummary,
  ReviewDetail,
  ReviewListApiResponse,
  ReviewDetailApiResponse,
} from "../../types/review";

const mockReviews: ReviewSummary[] = [
  {
    reviewId: 1,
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
  rating: 5,
  content: "빵이 정말 맛있고 매장 분위기도 좋았습니다.",
  visitDate: "2026-03-15",
  waitingTime: "UNDER_10_MIN",
  purchases: [{ name: "소금빵", price: 3500 }],
  imageUrls: [],
  createdAt: "2026-03-15T10:00:00",
  updatedAt: "2026-03-15T10:00:00",
};

function normalizeReviewSummary(raw: Record<string, unknown>): ReviewSummary {
  return {
    reviewId: Number(raw.reviewId ?? 0),
    userId: Number(raw.userId ?? 0),
    nickname:
      typeof raw.nickname === "string"
        ? raw.nickname
        : typeof raw.userNickname === "string"
        ? raw.userNickname
        : "사용자",
    rating: Number(raw.rating ?? 0),
    comment:
      typeof raw.comment === "string"
        ? raw.comment
        : typeof raw.content === "string"
        ? raw.content
        : "",
    createdAt: typeof raw.createdAt === "string" ? raw.createdAt : "",
    updatedAt: typeof raw.updatedAt === "string" ? raw.updatedAt : "",
    images: Array.isArray(raw.images)
      ? (raw.images as string[])
      : Array.isArray(raw.imageUrls)
      ? (raw.imageUrls as string[])
      : [],
  };
}

export async function getBakeryReviews(
  bakeryId: string
): Promise<ReviewSummary[]> {
  const useMock = process.env.NEXT_PUBLIC_USE_MOCK === "true";

  if (useMock) {
    return mockReviews;
  }

  const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!apiBaseUrl) {
    throw new Error("NEXT_PUBLIC_API_BASE_URL이 설정되지 않았습니다.");
  }

  const res = await fetch(`${apiBaseUrl}/api/v1/bakeries/${bakeryId}/reviews`, {
    next: { revalidate: 60 },
  });

  if (!res.ok) {
    throw new Error("리뷰 목록 조회 실패");
  }

  const json: ReviewListApiResponse = await res.json();
  const items = Array.isArray(json.data?.content) ? json.data.content : [];
  return items.map((item) => normalizeReviewSummary(item as Record<string, unknown>));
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
  return json.data;
}
