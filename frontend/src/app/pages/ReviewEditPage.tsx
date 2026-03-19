import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { motion } from "motion/react";
import Header from "../components/Header";
import { deleteReview, getReview, updateReview } from "../api/Review";
import type { ReviewResponse } from "../api/Review";
import { fetchMe } from "../api/Auth";
import type { UserInfo } from "../types/Auth";

export default function ReviewEditPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const reviewId = searchParams.get("reviewId");
  const redirect = searchParams.get("redirect") || "/";

  const parsedReviewId = useMemo(() => {
    if (!reviewId) return null;
    const value = Number(reviewId);
    return Number.isNaN(value) ? null : value;
  }, [reviewId]);

  const [review, setReview] = useState<ReviewResponse | null>(null);
  const [me, setMe] = useState<UserInfo | null>(null);

  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState("");
  const [images, setImages] = useState<File[]>([]);

  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);

  const previewUrls = useMemo(() => {
    return images.map((file) => ({
      file,
      url: URL.createObjectURL(file),
    }));
  }, [images]);

  useEffect(() => {
    return () => {
      previewUrls.forEach((item) => URL.revokeObjectURL(item.url));
    };
  }, [previewUrls]);

  useEffect(() => {
    const loadPageData = async () => {
      if (!parsedReviewId) {
        setIsLoading(false);
        return;
      }

      try {
        setIsLoading(true);

        const [reviewData, meData] = await Promise.all([
          getReview(parsedReviewId),
          fetchMe(),
        ]);

        if (!meData) {
          alert("로그인이 필요합니다.");
          navigate(`/login?redirect=${encodeURIComponent(window.location.pathname + window.location.search)}`, {
            replace: true,
          });
          return;
        }

        setMe(meData);
        setReview(reviewData);
        setRating(reviewData.rating ?? 5);
        setComment(reviewData.comment ?? "");

        // 프론트 UX 차원의 1차 체크
        if (
          typeof reviewData.userId === "number" &&
          typeof meData.id === "number" &&
          reviewData.userId !== meData.id
        ) {
          alert("내가 작성한 리뷰만 수정할 수 있습니다.");
          window.location.href = redirect;
          return;
        }
      } catch (error) {
        console.error("리뷰 상세 조회 실패:", error);
        alert("리뷰 정보를 불러오는 중 오류가 발생했습니다.");
        window.location.href = redirect;
      } finally {
        setIsLoading(false);
      }
    };

    loadPageData();
  }, [parsedReviewId, navigate, redirect]);

  const handleImageChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const selectedFiles = Array.from(e.target.files || []);
    if (!selectedFiles.length) return;

    setImages((prev) => [...prev, ...selectedFiles].slice(0, 5));
    e.target.value = "";
  };

  const handleRemoveImage = (targetIndex: number) => {
    setImages((prev) => prev.filter((_, index) => index !== targetIndex));
  };

  const handleSubmit = async () => {
    if (!parsedReviewId) {
      alert("잘못된 접근입니다. reviewId가 필요합니다.");
      return;
    }

    if (!comment.trim()) {
      alert("리뷰 내용을 입력해주세요.");
      return;
    }

    try {
      setIsSubmitting(true);

      await updateReview(parsedReviewId, {
        rating,
        comment: comment.trim(),
        images,
      });

      alert("리뷰가 수정되었습니다.");
      window.location.href = redirect;
    } catch (error) {
      console.error("리뷰 수정 실패:", error);
      alert("리뷰 수정 중 오류가 발생했습니다.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleDelete = async () => {
    if (!parsedReviewId) {
      alert("잘못된 접근입니다. reviewId가 필요합니다.");
      return;
    }

    const confirmed = window.confirm("리뷰를 삭제하시겠습니까?");
    if (!confirmed) return;

    try {
      setIsDeleting(true);

      await deleteReview(parsedReviewId);

      alert("리뷰가 삭제되었습니다.");
      window.location.href = redirect;
    } catch (error) {
      console.error("리뷰 삭제 실패:", error);
      alert("리뷰 삭제 중 오류가 발생했습니다.");
    } finally {
      setIsDeleting(false);
    }
  };

  const handleCancel = () => {
    window.location.href = redirect;
  };

  if (!parsedReviewId) {
    return (
      <div className="min-h-screen bg-transparent">
        <Header title="리뷰 수정" />
        <div className="max-w-3xl mx-auto px-4 py-20 text-center text-primary">
          잘못된 접근입니다. reviewId가 필요합니다.
        </div>
      </div>
    );
  }

  if (isLoading) {
    return (
      <div className="min-h-screen bg-transparent">
        <Header title="리뷰 수정" />
        <div className="max-w-3xl mx-auto px-4 py-20 text-center text-primary">
          리뷰 정보를 불러오는 중...
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-transparent">
      <Header title="리뷰 수정" />

      <div className="max-w-3xl mx-auto px-4 py-8">
        <motion.div
          initial={{ opacity: 0, y: 24 }}
          animate={{ opacity: 1, y: 0 }}
          className="relative w-full bg-[#f9f9f9] shadow-2xl text-[#333] overflow-hidden"
          style={{ filter: "drop-shadow(0 20px 25px rgba(0,0,0,0.12))" }}
        >
          <div className="px-6 py-10 sm:px-10">
            <div className="text-center mb-8">
              <p className="text-[10px] font-bold tracking-[0.4em] text-primary/50 mb-3 uppercase">
                *** Review Receipt ***
              </p>
              <h2 className="text-3xl font-black text-primary mb-2 tracking-tight">
                리뷰 수정하기
              </h2>
              <p className="text-sm text-primary/60">
                {review?.nickname || review?.username || me?.nickname || "내 리뷰"}
              </p>
            </div>

            <div className="space-y-6">
              <div className="space-y-3 border-t-2 border-primary pt-6">
                <div className="flex justify-between text-lg font-black text-primary mb-4">
                  <span>RATING</span>
                  <span>{rating}.0</span>
                </div>

                <div className="flex items-center justify-center gap-2">
                  {[1, 2, 3, 4, 5].map((star) => (
                    <button
                      key={star}
                      type="button"
                      onClick={() => setRating(star)}
                      className={`text-3xl transition-transform hover:scale-110 ${
                        star <= rating ? "opacity-100" : "opacity-30"
                      }`}
                    >
                      ★
                    </button>
                  ))}
                </div>
              </div>

              <div className="border-b border-dashed border-primary/30 my-4" />

              <div className="space-y-3">
                <h3 className="text-lg font-black text-primary uppercase tracking-tighter">
                  Review Message
                </h3>
                <textarea
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                  placeholder="빵 맛, 분위기, 재방문 의사 등을 자유롭게 남겨주세요."
                  className="w-full min-h-[220px] resize-none bg-white border-2 border-primary/20 rounded-sm px-4 py-4 text-sm text-primary outline-none focus:border-primary/40 leading-relaxed"
                  maxLength={500}
                />
                <div className="text-right text-[11px] text-primary/40">
                  {comment.length} / 500
                </div>
              </div>

              <div className="border-b border-dashed border-primary/30 my-4" />

              <div className="space-y-4">
                <h3 className="text-lg font-black text-primary uppercase tracking-tighter">
                  Photo Attachments
                </h3>

                <label className="w-full flex items-center justify-center px-4 py-6 border-2 border-dashed border-primary/30 bg-white cursor-pointer hover:bg-primary/5 transition-colors">
                  <div className="text-center">
                    <p className="text-sm font-bold text-primary mb-1">
                      사진 업로드
                    </p>
                    <p className="text-[11px] text-primary/50">
                      최대 5장까지 첨부할 수 있습니다
                    </p>
                  </div>
                  <input
                    type="file"
                    accept="image/*"
                    multiple
                    onChange={handleImageChange}
                    className="hidden"
                  />
                </label>

                {previewUrls.length > 0 && (
                  <div className="flex gap-3 overflow-x-auto pb-2 scrollbar-hide">
                    {previewUrls.map((item, index) => (
                      <div
                        key={`${item.file.name}-${index}`}
                        className="relative shrink-0"
                      >
                        <div className="w-24 h-24 bg-white border border-primary/10 rounded overflow-hidden">
                          <img
                            src={item.url}
                            alt={`preview-${index}`}
                            className="w-full h-full object-cover"
                          />
                        </div>
                        <button
                          type="button"
                          onClick={() => handleRemoveImage(index)}
                          className="absolute -top-2 -right-2 w-6 h-6 rounded-full bg-black text-white text-xs flex items-center justify-center"
                        >
                          ✕
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="border-b border-dashed border-primary/30 my-4" />

              <div className="flex flex-col gap-3 pt-2 sm:flex-row">
                <button
                  type="button"
                  onClick={handleCancel}
                  className="flex-1 py-3 border-2 border-primary/20 text-primary rounded-none font-bold hover:bg-primary/5 transition-colors"
                >
                  취소
                </button>

                <button
                  type="button"
                  onClick={handleDelete}
                  disabled={isDeleting || isSubmitting}
                  className="flex-1 py-3 border-2 border-red-300 text-red-500 rounded-none font-bold hover:bg-red-50 transition-colors disabled:opacity-60"
                >
                  {isDeleting ? "삭제 중..." : "리뷰 삭제"}
                </button>

                <button
                  type="button"
                  onClick={handleSubmit}
                  disabled={isSubmitting || isDeleting}
                  className="flex-[2] py-3 bg-primary text-white rounded-none font-bold hover:bg-primary/90 transition-all disabled:opacity-60"
                >
                  {isSubmitting ? "수정 중..." : "리뷰 수정"}
                </button>
              </div>
            </div>
          </div>
        </motion.div>
      </div>
    </div>
  );
}