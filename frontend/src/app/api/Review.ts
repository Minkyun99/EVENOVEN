import { apiFetchWithAuth } from "../../shared/auth/apiFetchWithAuth";

export interface CreateReviewRequest {
  rating: number;
  comment: string;
  images?: File[];
}

export interface UpdateReviewRequest {
  rating?: number;
  comment?: string;
  images?: File[];
}

export interface ReviewResponse {
  reviewId: number;
  bakeryId?: number;
  userId?: number;
  username?: string;
  nickname?: string;
  rating: number;
  comment: string;
  createdAt?: string;
  updatedAt?: string;
  images?: string[];
}

interface ApiResponse<T> {
  success?: boolean;
  code?: string;
  message?: string;
  data?: T;
}

function buildReviewFormData(payload: {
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
    reviewId: raw.reviewId ?? raw.id,
    bakeryId: raw.bakeryId,
    userId: raw.userId,
    username: raw.username,
    nickname: raw.nickname ?? raw.username,
    rating: raw.rating,
    comment: raw.comment,
    createdAt: raw.createdAt,
    updatedAt: raw.updatedAt,
    images: raw.images ?? [],
  };
}

async function parseApiData<T>(response: Response): Promise<T> {
  const json = await response.json();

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
          body: buildReviewFormData(payload),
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
  const hasImages = !!payload.images?.length;

  const response = await apiFetchWithAuth(
    `/api/v1/reviews/${reviewId}`,
    hasImages
      ? {
          method: "PATCH",
          body: buildReviewFormData(payload),
        }
      : {
          method: "PATCH",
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

  // 응답 body가 있든 없든 안전하게 소비
  await response.text().catch(() => {});
}