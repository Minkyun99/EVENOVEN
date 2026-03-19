import { apiFetchWithAuth } from "../../shared/auth/apiFetchWithAuth";

export interface CreateReviewRequest {
  rating: number;
  comment: string;
  images?: File[];
}

export interface PurchaseItem {
  name: string;
  price: number;
}

export interface UpdateReviewRequest {
  rating?: number;
  content?: string;
  visitDate?: string;
  waitingTime?: string;
  purchases?: PurchaseItem[];
  imageUrls?: string[];
}

export interface ReviewResponse {
  reviewId: number;
  bakeryId?: string | number;
  bakeryName?: string;
  userId?: number;
  username?: string;
  nickname?: string;
  rating: number;
  comment: string;
  visitDate?: string;
  waitingTime?: string;
  purchases?: PurchaseItem[];
  createdAt?: string;
  updatedAt?: string;
  images?: string[];
}

export interface ReviewPageResponse {
  content: ReviewResponse[];
  page: number;
  size: number;
  totalElements: number;
  totalPages: number;
  hasNext: boolean;
}

interface ApiResponse<T> {
  success?: boolean;
  code?: string;
  message?: string;
  data?: T;
}

function buildCreateReviewFormData(payload: {
  rating?: number;
  comment?: string;
  images?: File[];
}) {
  const formData = new FormData();

  if (typeof payload.rating === "number") {
    formData.append("rating", String(payload.rating));
  }

  if (typeof payload.comment === "string") {
    formData.append("comment", payload.comment);
  }

  if (payload.images?.length) {
    payload.images.forEach((file) => {
      formData.append("images", file);
    });
  }

  return formData;
}

function normalizeReview(raw: any): ReviewResponse {
  return {
    reviewId: Number(raw.reviewId ?? raw.id),
    bakeryId: raw.bakeryId,
    bakeryName: raw.bakeryName,
    userId: raw.userId,
    username: raw.username,
    nickname: raw.nickname ?? raw.username,
    rating: Number(raw.rating ?? 0),
    comment: raw.comment ?? raw.content ?? "",
    visitDate: raw.visitDate,
    waitingTime: raw.waitingTime,
    purchases: Array.isArray(raw.purchases) ? raw.purchases : [],
    createdAt: raw.createdAt,
    updatedAt: raw.updatedAt,
    images: Array.isArray(raw.images)
      ? raw.images
      : Array.isArray(raw.imageUrls)
      ? raw.imageUrls
      : [],
  };
}

async function parseApiData<T>(response: Response): Promise<T> {
  const text = await response.text();

  if (!text) {
    return {} as T;
  }

  const json = JSON.parse(text);

  if (json && typeof json === "object" && "data" in json) {
    return (json as ApiResponse<T>).data as T;
  }

  return json as T;
}

export async function createReview(
  bakeryId: number | string,
  payload: CreateReviewRequest
): Promise<ReviewResponse> {
  const hasImages = !!payload.images?.length;

  const response = await apiFetchWithAuth(
    `/api/v1/bakeries/${bakeryId}/reviews`,
    hasImages
      ? {
          method: "POST",
          body: buildCreateReviewFormData(payload),
        }
      : {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            rating: payload.rating,
            comment: payload.comment,
          }),
        }
  );

  if (response.status === 401) {
    throw new Error("로그인이 필요합니다.");
  }

  if (!response.ok) {
    throw new Error("리뷰 작성 실패");
  }

  const data = await parseApiData<any>(response);
  return normalizeReview(data);
}

export async function getMyReviews(
  page = 0,
  size = 5
): Promise<ReviewPageResponse> {
  const response = await apiFetchWithAuth(
    `/api/v1/users/me/reviews?page=${page}&size=${size}`,
    {
      method: "GET",
    }
  );

  if (response.status === 401) {
    throw new Error("로그인이 필요합니다.");
  }

  if (!response.ok) {
    throw new Error("내 리뷰 목록 조회 실패");
  }

  const data = await parseApiData<any>(response);

  return {
    content: Array.isArray(data?.content)
      ? data.content.map(normalizeReview)
      : [],
    page: Number(data?.page ?? page),
    size: Number(data?.size ?? size),
    totalElements: Number(data?.totalElements ?? 0),
    totalPages: Number(data?.totalPages ?? 0),
    hasNext: Boolean(data?.hasNext ?? false),
  };
}

export async function getReview(
  reviewId: number | string
): Promise<ReviewResponse> {
  const response = await apiFetchWithAuth(`/api/v1/reviews/${reviewId}`, {
    method: "GET",
  });

  if (response.status === 401) {
    throw new Error("로그인이 필요합니다.");
  }

  if (!response.ok) {
    throw new Error("리뷰 상세 조회 실패");
  }

  const data = await parseApiData<any>(response);
  return normalizeReview(data);
}

export async function updateReview(
  reviewId: number | string,
  payload: UpdateReviewRequest
): Promise<ReviewResponse> {
  const response = await apiFetchWithAuth(`/api/v1/reviews/${reviewId}`, {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      rating: payload.rating,
      content: payload.content,
      visitDate: payload.visitDate,
      waitingTime: payload.waitingTime,
      purchases: payload.purchases ?? [],
      imageUrls: payload.imageUrls ?? [],
    }),
  });

  if (response.status === 401) {
    throw new Error("로그인이 필요합니다.");
  }

  if (response.status === 403) {
    throw new Error("수정 권한이 없습니다.");
  }

  if (response.status === 404) {
    throw new Error("리뷰를 찾을 수 없습니다.");
  }

  if (!response.ok) {
    throw new Error("리뷰 수정 실패");
  }

  const data = await parseApiData<any>(response);
  return normalizeReview(data);
}

export async function deleteReview(
  reviewId: number | string
): Promise<void> {
  const response = await apiFetchWithAuth(`/api/v1/reviews/${reviewId}`, {
    method: "DELETE",
  });

  if (response.status === 401) {
    throw new Error("로그인이 필요합니다.");
  }

  if (!response.ok) {
    throw new Error("리뷰 삭제 실패");
  }

  await response.text().catch(() => {});
}