"use client";

import { useState } from "react";
import type { CurrentUser } from "../../types/auth";
import type { Review } from "../../types/review";
import {
  deleteReviewClient,
  updateReviewClient,
} from "../../lib/api/reviews.client";
import ReviewForm from "./ReviewForm";

type ReviewItemProps = {
  review: Review;
  currentUser: CurrentUser | null;
  onChanged: () => void;
};

export default function ReviewItem({
  review,
  currentUser,
  onChanged,
}: ReviewItemProps) {
  const [isEditing, setIsEditing] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const isMyReview = currentUser?.userId === review.userId;

  const handleDelete = async () => {
    const confirmed = window.confirm("리뷰를 삭제하시겠습니까?");
    if (!confirmed) return;

    try {
      setIsSubmitting(true);
      await deleteReviewClient(review.reviewId);
      onChanged();
    } catch (error) {
      console.error(error);
      alert("리뷰 삭제 중 오류가 발생했습니다.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleEditSubmit = async (payload: {
    rating: number;
    comment: string;
  }) => {
    try {
      setIsSubmitting(true);
      await updateReviewClient(review.reviewId, payload);
      setIsEditing(false);
      onChanged();
    } catch (error) {
      console.error(error);
      alert("리뷰 수정 중 오류가 발생했습니다.");
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="group border-t border-primary/10 pt-5">
      {!isEditing ? (
        <>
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
                <button
                  onClick={() => setIsEditing(true)}
                  className="text-xs text-primary/70 hover:text-primary"
                  disabled={isSubmitting}
                >
                  수정
                </button>
                <button
                  onClick={handleDelete}
                  className="text-xs text-red-500 hover:opacity-80"
                  disabled={isSubmitting}
                >
                  삭제
                </button>
              </div>
            )}
          </div>
        </>
      ) : (
        <ReviewForm
          mode="edit"
          initialValue={{
            rating: review.rating,
            comment: review.comment,
          }}
          isSubmitting={isSubmitting}
          onSubmit={handleEditSubmit}
          onCancel={() => setIsEditing(false)}
        />
      )}
    </div>
  );
}