"use client";

import type { CurrentUser } from "../../types/auth";
import type { ReviewSummary } from "../../types/review";

type ReviewItemProps = {
  review: ReviewSummary;
  currentUser: CurrentUser | null;
  redirectUrl: string;
};

export default function ReviewItem({
  review,
  currentUser,
  redirectUrl,
}: ReviewItemProps) {
  const reactAppUrl =
    process.env.NEXT_PUBLIC_REACT_APP_URL || "http://localhost:5173";

  const isMyReview = currentUser?.userId === review.userId;

  const reviewEditUrl =
    `${reactAppUrl}/review/edit` +
    `?reviewId=${encodeURIComponent(String(review.reviewId))}` +
    `&redirect=${encodeURIComponent(redirectUrl)}`;

  const reviewDeleteUrl =
    `${reactAppUrl}/review/delete` +
    `?reviewId=${encodeURIComponent(String(review.reviewId))}` +
    `&redirect=${encodeURIComponent(redirectUrl)}`;

  return (
    <div className="group border-t border-primary/10 pt-5">
      <div className="flex justify-between items-center mb-2">
        <span className="font-bold text-primary border-b border-primary/20">
          {review.nickname}
        </span>
        <span className="text-xs font-bold text-primary">
          ★ {review.rating}.0
        </span>
      </div>

      <p className="text-sm text-primary/80 leading-relaxed mb-3">
        {review.comment}
      </p>

      <div className="flex items-center justify-between">
        <p className="text-[10px] text-gray-400">
          {new Date(review.createdAt).toLocaleDateString("ko-KR")}
        </p>

        {isMyReview && (
          <div className="flex gap-2">
            <a
              href={reviewEditUrl}
              className="text-xs text-primary/70 hover:text-primary"
            >
              수정
            </a>
            <a
              href={reviewDeleteUrl}
              className="text-xs text-red-500 hover:opacity-80"
            >
              삭제
            </a>
          </div>
        )}
      </div>
    </div>
  );
}