"use client";

import type { CurrentUser } from "../../types/auth";
import type { ReviewSummary } from "../../types/review";
import ReviewItem from "./ReviewItem";

type ReviewSectionProps = {
  initialReviews: ReviewSummary[];
  currentUser: CurrentUser | null;
  redirectUrl: string;
};

export default function ReviewSection({
  initialReviews,
  currentUser,
  redirectUrl,
}: ReviewSectionProps) {
  return (
    <section className="pb-4 space-y-3">
      <div className="space-y-8">
        {initialReviews.length > 0 ? (
          initialReviews.map((review) => (
            <ReviewItem
              key={review.reviewId}
              review={review}
              currentUser={currentUser}
              redirectUrl={redirectUrl}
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
