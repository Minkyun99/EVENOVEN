import type { ReviewPageResponse } from "../app/api/Review";

export const mockMyReviewPage: ReviewPageResponse = {
  content: [
    {
      reviewId: 101,
      bakeryId: "550e8400-e29b-41d4-a716-446655440000",
      bakeryName: "몽심 베이커리",
      rating: 3.5,
      comment: "크로와상이 정말 바삭하고 버터 풍미가 진해서 좋았습니다. 재방문 의사 있습니다.",
      visitDate: "2026-03-08",
      waitingTime: "UNDER_10_MIN",
      purchases: [
        { name: "크로와상", price: 3800 },
        { name: "소금빵", price: 3500 },
      ],
      createdAt: "2026-03-06T10:15:30",
      updatedAt: "2026-03-06T10:20:00",
      images: [
        "https://images.unsplash.com/photo-1555507036-ab1f4038808a?q=80&w=1200&auto=format&fit=crop",
      ],
    },
    {
      reviewId: 102,
      bakeryId: "660e8400-e29b-41d4-a716-446655440001",
      bakeryName: "오븐스토리",
      rating: 4.5,
      comment: "소보루빵이 고소하고 전체적으로 무난하게 맛있었습니다.",
      visitDate: "2026-03-05",
      waitingTime: "UNDER_10_MIN",
      purchases: [{ name: "소보루빵", price: 2800 }],
      createdAt: "2026-03-05T14:05:00",
      updatedAt: "2026-03-05T14:05:00",
      images: [],
    },
    {
      reviewId: 103,
      bakeryId: "770e8400-e29b-41d4-a716-446655440002",
      bakeryName: "버터하우스",
      rating: 5.0,
      comment: "여기 바게트는 겉은 바삭하고 속은 촉촉해서 정말 만족스러웠습니다. 다음에도 꼭 다시 오고 싶습니다.",
      visitDate: "2026-03-01",
      waitingTime: "UNDER_30_MIN",
      purchases: [
        { name: "바게트", price: 4200 },
        { name: "잠봉뵈르", price: 6900 },
      ],
      createdAt: "2026-03-02T09:22:11",
      updatedAt: "2026-03-02T09:30:00",
      images: [
        "https://images.unsplash.com/photo-1608198093002-ad4e005484ec?q=80&w=1200&auto=format&fit=crop",
        "https://images.unsplash.com/photo-1509440159596-0249088772ff?q=80&w=1200&auto=format&fit=crop",
      ],
    },
  ],
  page: 0,
  size: 5,
  totalElements: 3,
  totalPages: 1,
  hasNext: false,
};