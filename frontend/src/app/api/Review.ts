import { apiFetchWithAuth } from "../../shared/auth/apiFetchWithAuth";
import type {
  CreateReviewRequest,
  PurchaseItem,
  Review,
  ReviewPage,
  UpdateReviewRequest,
} from "../types/Review";

interface ApiResponse<T> {
  success?: boolean;
  code?: string;
  message?: string;
  data?: T;
}


function getApiErrorMessage(status: number, code?: string, fallback?: string): string {
  switch (code) {
    case "REVIEW_INVALID_RATING":
      return "평점은 0점 이상 5점 이하로 입력해주세요.";
    case "REVIEW_CONTENT_TOO_LONG":
      return "리뷰 내용은 500자 이하로 입력해주세요.";
    case "REVIEW_INVALID_VISIT_DATE":
      return "방문일 형식이 올바르지 않습니다.";
    case "REVIEW_INVALID_WAITING_TIME":
      return "대기 시간 값이 올바르지 않습니다.";
    case "REVIEW_IMAGE_LIMIT_EXCEEDED":
      return "이미지는 최대 5장까지 첨부할 수 있습니다.";
    case "REVIEW_IMAGE_TOO_LARGE":
      return "이미지 용량이 제한을 초과했습니다.";
    case "REVIEW_FORBIDDEN":
      return "해당 리뷰를 수정하거나 삭제할 권한이 없습니다.";
    case "REVIEW_NOT_FOUND":
      return "리뷰를 찾을 수 없습니다.";
    case "BAKERY_NOT_FOUND":
      return "존재하지 않는 빵집입니다.";
    case "AUTH_UNAUTHORIZED":
      return "로그인이 필요합니다.";
    default:
      if (status === 401) return "로그인이 필요합니다.";
      if (status === 403) return "권한이 없습니다.";
      if (status === 404) return fallback ?? "대상을 찾을 수 없습니다.";
      return fallback ?? "요청 처리 중 오류가 발생했습니다.";
  }
}

async function parseApiResponse<T>(response: Response): Promise<ApiResponse<T> | T> {
  const text = await response.text();

  if (!text) {
    return {} as T;
  }

  return JSON.parse(text) as ApiResponse<T> | T;
}

function normalizeReview(raw: any): Review {
  return {
    reviewId: Number(raw.reviewId ?? raw.id),
    bakeryId: raw.bakeryId,
    bakeryName: raw.bakeryName,
    userId: raw.userId,
    username: raw.username,
    nickname: raw.nickname ?? raw.username,
    rating: Number(raw.rating ?? 0),
    comment: raw.comment ?? raw.content ?? "",
    visitDate: raw.visitDate ?? null,
    waitingTime: raw.waitingTime ?? null,
    purchases: Array.isArray(raw.purchases)
      ? (raw.purchases as PurchaseItem[])
      : [],
    createdAt: raw.createdAt,
    updatedAt: raw.updatedAt,
    images: Array.isArray(raw.images)
      ? raw.images
      : Array.isArray(raw.imageUrls)
      ? raw.imageUrls
      : [],
  };
}



export async function createReview(
  bakeryId: string,
  payload: CreateReviewRequest
): Promise<Review> {
  const response = await apiFetchWithAuth(
    `/api/v1/bakeries/${bakeryId}/reviews`,
    {
      method: "POST",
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
    }
  );

  const parsed = await parseApiResponse<any>(response);
  const api = parsed as ApiResponse<any>;

  if (!response.ok) {
    throw new Error(
      getApiErrorMessage(response.status, api?.code, api?.message ?? "리뷰 작성 실패")
    );
  }

  const data = api && typeof api === "object" && "data" in api ? api.data : parsed;
  return normalizeReview(data);
}

export async function getMyReviews(
  page = 0,
  size = 5
): Promise<ReviewPage> {
  const response = await apiFetchWithAuth(
    `/api/v1/users/me/reviews?page=${page}&size=${size}`,
    {
      method: "GET",
    }
  );

  const parsed = await parseApiResponse<any>(response);
  const api = parsed as ApiResponse<any>;

  if (!response.ok) {
    throw new Error(
      getApiErrorMessage(response.status, api?.code, api?.message ?? "내 리뷰 목록 조회 실패")
    );
  }

  const data = api && typeof api === "object" && "data" in api ? api.data : parsed;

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

export async function getUserReviews(
  userId: number | string,
  page = 0,
  size = 5
): Promise<ReviewPage> {
  const response = await apiFetchWithAuth(
    `/api/v1/users/${userId}/reviews?page=${page}&size=${size}`,
    {
      method: "GET",
    }
  );

  const parsed = await parseApiResponse<any>(response);
  const api = parsed as ApiResponse<any>;

  if (!response.ok) {
    throw new Error(
      getApiErrorMessage(response.status, api?.code, api?.message ?? "리뷰 목록 조회 실패")
    );
  }

  const data = api && typeof api === "object" && "data" in api ? api.data : parsed;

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
): Promise<Review> {
  const response = await apiFetchWithAuth(`/api/v1/reviews/${reviewId}`, {
    method: "GET",
  });

  const parsed = await parseApiResponse<any>(response);
  const api = parsed as ApiResponse<any>;

  if (!response.ok) {
    throw new Error(
      getApiErrorMessage(response.status, api?.code, api?.message ?? "리뷰 상세 조회 실패")
    );
  }

  const data = api && typeof api === "object" && "data" in api ? api.data : parsed;
  return normalizeReview(data);
}

export async function updateReview(
  reviewId: number | string,
  payload: UpdateReviewRequest
): Promise<Review> {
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

  const parsed = await parseApiResponse<any>(response);
  const api = parsed as ApiResponse<any>;

  if (!response.ok) {
    throw new Error(
      getApiErrorMessage(response.status, api?.code, api?.message ?? "리뷰 수정 실패")
    );
  }

  const data = api && typeof api === "object" && "data" in api ? api.data : parsed;
  return normalizeReview(data);
}

export async function deleteReview(
  reviewId: number | string
): Promise<void> {
  const response = await apiFetchWithAuth(`/api/v1/reviews/${reviewId}`, {
    method: "DELETE",
  });

  const parsed = await parseApiResponse<any>(response);
  const api = parsed as ApiResponse<any>;

  if (!response.ok) {
    throw new Error(
      getApiErrorMessage(response.status, api?.code, api?.message ?? "리뷰 삭제 실패")
    );
  }
}