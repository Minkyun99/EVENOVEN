"use client";

import type { ReviewSummary } from "../../types/review";

type ReviewItemProps = {
  review: ReviewSummary;
};

export default function ReviewItem({ review }: ReviewItemProps) {
  return (
    <div className="group border-t border-primary/10 pt-5">
      <div className="flex justify-between items-center mb-2">
        <span className="font-bold text-primary border-b border-primary/20">
          {review.nickname}
        </span>
        <span className="text-xs font-bold text-primary">
          ★ {review.rating}
        </span>
      </div>

      <p className="text-sm text-primary/80 leading-relaxed mb-3">
        {review.comment}
      </p>

      {review.images.length > 0 && (
        <div className="flex gap-2 overflow-x-auto mb-3 pb-1">
          {review.images.map((imageUrl, index) => (
            <img
              key={`${imageUrl}-${index}`}
              src={imageUrl}
              alt={`review-${index + 1}`}
              className="w-24 h-24 object-cover rounded border border-primary/10 shrink-0 bg-white"
              loading="lazy"
            />
          ))}
        </div>
      )}
    </div>
  );
}