import type {
  CreateReviewRequest,
  UpdateReviewRequest,
} from "../../types/review";
import { apiFetchWithAuth } from "@/shared/auth/apiFetchWithAuth";


export async function createReviewClient(
  bakeryId: string,
  payload: CreateReviewRequest
) {
  const useMock = process.env.NEXT_PUBLIC_USE_MOCK === "true";

  if (useMock) {
    return {
      success: true,
      message: "Mock 리뷰 작성 성공",
      data: {
        reviewId: Date.now(),
        ...payload,
      },
    };
  }

  const res = await apiFetchWithAuth(`/api/v1/bakeries/${bakeryId}/reviews`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  if (res.status === 401) {
    throw new Error("로그인이 필요합니다.");
  }

  if (!res.ok) {
    throw new Error("리뷰 작성 실패");
  }

  return res.json();
}

export async function updateReviewClient(
  reviewId: number,
  payload: UpdateReviewRequest
) {
  const useMock = process.env.NEXT_PUBLIC_USE_MOCK === "true";

  if (useMock) {
    return {
      success: true,
      message: "Mock 리뷰 수정 성공",
      data: {
        reviewId,
        ...payload,
      },
    };
  }

  const res = await apiFetchWithAuth(`/api/v1/reviews/${reviewId}`, {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  if (res.status === 401) {
    throw new Error("로그인이 필요합니다.");
  }

  if (!res.ok) {
    throw new Error("리뷰 수정 실패");
  }

  return res.json();
}

export async function deleteReviewClient(reviewId: number) {
  const useMock = process.env.NEXT_PUBLIC_USE_MOCK === "true";

  if (useMock) {
    return {
      success: true,
      message: "Mock 리뷰 삭제 성공",
      data: { reviewId },
    };
  }

  const res = await apiFetchWithAuth(`/api/v1/reviews/${reviewId}`, {
    method: "DELETE",
  });

  if (res.status === 401) {
    throw new Error("로그인이 필요합니다.");
  }

  if (!res.ok) {
    throw new Error("리뷰 삭제 실패");
  }

  return res.json();
}