"use client";

import { useState } from "react";
import type { Review } from "../../types/review";

type ReviewFormProps = {
  mode: "create" | "edit";
  initialValue?: Pick<Review, "rating" | "comment">;
  isSubmitting?: boolean;
  onSubmit: (payload: { rating: number; comment: string }) => Promise<void>;
  onCancel?: () => void;
};

export default function ReviewForm({
  mode,
  initialValue,
  isSubmitting = false,
  onSubmit,
  onCancel,
}: ReviewFormProps) {
  const [rating, setRating] = useState<number>(initialValue?.rating ?? 5);
  const [comment, setComment] = useState<string>(initialValue?.comment ?? "");
  const [error, setError] = useState<string>("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (!comment.trim()) {
      setError("리뷰 내용을 입력해주세요.");
      return;
    }

    if (rating < 1 || rating > 5) {
      setError("평점은 1점부터 5점까지 입력해주세요.");
      return;
    }

    setError("");

    await onSubmit({
      rating,
      comment: comment.trim(),
    });
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-4 border border-primary/15 bg-white p-4 rounded-sm">
      <div>
        <label className="block text-xs font-bold text-primary/70 mb-2 uppercase">
          Rating
        </label>
        <select
          value={rating}
          onChange={(e) => setRating(Number(e.target.value))}
          className="w-full border border-primary/20 px-3 py-2 text-sm text-primary outline-none"
          disabled={isSubmitting}
        >
          {[5, 4, 3, 2, 1].map((score) => (
            <option key={score} value={score}>
              {score}점
            </option>
          ))}
        </select>
      </div>

      <div>
        <label className="block text-xs font-bold text-primary/70 mb-2 uppercase">
          Comment
        </label>
        <textarea
          value={comment}
          onChange={(e) => setComment(e.target.value)}
          rows={4}
          placeholder="빵집에 대한 후기를 남겨주세요."
          className="w-full border border-primary/20 px-3 py-2 text-sm text-primary outline-none resize-none"
          disabled={isSubmitting}
        />
      </div>

      {error && (
        <p className="text-sm text-red-500">{error}</p>
      )}

      <div className="flex gap-2">
        <button
          type="submit"
          disabled={isSubmitting}
          className="px-4 py-2 bg-primary text-white text-sm font-bold hover:opacity-90 disabled:opacity-50"
        >
          {isSubmitting
            ? "처리 중..."
            : mode === "create"
            ? "리뷰 작성"
            : "리뷰 수정"}
        </button>

        {onCancel && (
          <button
            type="button"
            onClick={onCancel}
            disabled={isSubmitting}
            className="px-4 py-2 border border-primary/20 text-primary text-sm font-bold hover:bg-primary/5"
          >
            취소
          </button>
        )}
      </div>
    </form>
  );
}