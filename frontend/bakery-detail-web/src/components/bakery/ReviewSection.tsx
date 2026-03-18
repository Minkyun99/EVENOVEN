"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import type { CurrentUser } from "../../types/auth";
import type { Review } from "../../types/review";
import { createReviewClient } from "../../lib/api/reviews.client";
import ReviewForm from "./ReviewForm";
import ReviewItem from "./ReviewItem";

type ReviewSectionProps = {
  bakeryId: string;
  initialReviews: Review[];
  currentUser: CurrentUser | null;
};

export default function ReviewSection({
  bakeryId,
  initialReviews,
  currentUser,
}: ReviewSectionProps) {
  const router = useRouter();
  const [isWriting, setIsWriting] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleCreateSubmit = async (payload: {
    rating: number;
    comment: string;
  }) => {
    try {
      setIsSubmitting(true);
      await createReviewClient(bakeryId, payload);
      setIsWriting(false);
      router.refresh();
    } catch (error) {
      console.error(error);
      alert("리뷰 작성 중 오류가 발생했습니다.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleLoginRedirect = () => {
    const appUrl = process.env.NEXT_PUBLIC_APP_URL || "http://localhost:5173";
    const redirectUrl = window.location.href;
    window.location.href = `${appUrl}/login?redirect=${encodeURIComponent(
      redirectUrl
    )}`;
  };

  return (
    <section className="pb-4 space-y-3 border-t-2 border-primary pt-6 mt-8">
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-black text-primary uppercase tracking-tighter">
          Customer Reviews
        </h2>

        {currentUser ? (
          <button
            onClick={() => setIsWriting((prev) => !prev)}
            className="px-3 py-2 text-xs font-bold border border-primary/20 text-primary hover:bg-primary/5"
          >
            {isWriting ? "작성 취소" : "리뷰 작성"}
          </button>
        ) : (
          <button
            onClick={handleLoginRedirect}
            className="px-3 py-2 text-xs font-bold border border-primary/20 text-primary hover:bg-primary/5"
          >
            로그인 후 작성
          </button>
        )}
      </div>

      {isWriting && currentUser && (
        <ReviewForm
          mode="create"
          isSubmitting={isSubmitting}
          onSubmit={handleCreateSubmit}
          onCancel={() => setIsWriting(false)}
        />
      )}

      <div className="space-y-8">
        {initialReviews.length > 0 ? (
          initialReviews.map((review) => (
            <ReviewItem
              key={review.reviewId}
              review={review}
              currentUser={currentUser}
              onChanged={() => router.refresh()}
            />
          ))
        ) : (
          <p className="text-sm text-primary/60">
            아직 등록된 리뷰가 없습니다. 첫 리뷰를 남겨보세요.
          </p>
        )}
      </div>
    </section>
  );
}