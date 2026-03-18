import type {
  Review,
  ReviewListApiResponse,
  ReviewDetailApiResponse,
} from "../../types/review";

const mockReviews: Review[] = [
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

export async function getBakeryReviews(
  bakeryId: string
): Promise<Review[]> {
  const useMock = process.env.NEXT_PUBLIC_USE_MOCK === "true";

  if (useMock) {
    return mockReviews;
  }

  const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!apiBaseUrl) {
    throw new Error("NEXT_PUBLIC_API_BASE_URL이 설정되지 않았습니다.");
  }

  const res = await fetch(
    `${apiBaseUrl}/api/v1/bakeries/${bakeryId}/reviews`,
    {
      next: { revalidate: 60 },
    }
  );

  if (!res.ok) {
    throw new Error("리뷰 목록 조회 실패");
  }

  const json: ReviewListApiResponse | { data: Review[] } = await res.json();
  return json.data;
}

export async function getReviewDetail(
  reviewId: number
): Promise<Review | null> {
  const useMock = process.env.NEXT_PUBLIC_USE_MOCK === "true";

  if (useMock) {
    return mockReviews.find((review) => review.reviewId === reviewId) ?? null;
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

  const json: ReviewDetailApiResponse | { data: Review } = await res.json();
  return json.data;
}