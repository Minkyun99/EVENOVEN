"use client";

import type { ReviewSummary } from "../../types/review";
import ReviewItem from "./ReviewItem";

type ReviewSectionProps = {
  initialReviews: ReviewSummary[];
};

export default function ReviewSection({
  initialReviews,
}: ReviewSectionProps) {
  return (
    <section className="pb-4 space-y-3">
      <div className="space-y-6">
        {initialReviews.length > 0 ? (
          initialReviews.map((review) => (
            <ReviewItem
              key={review.reviewId}
              review={review}
            />
          ))
        ) : (
          <p className="text-sm text-primary/60">
            아직 등록된 리뷰가 없습니다.
          </p>
        )}
      </div>
    </section>
  );
}