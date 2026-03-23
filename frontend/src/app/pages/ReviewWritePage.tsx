import { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { motion } from "motion/react";
import Header from "../components/Header";
import { createReview } from "../api/Review";
import { uploadImagesToCloudinary } from "../../shared/lib/cloudinary";
import {
  prepareReviewImages,
  REVIEW_IMAGE_LIMITS,
} from "../../shared/lib/reviewImage";
import type { WaitingTime } from "../../types/Review";

const WAITING_TIME_OPTIONS: { value: WaitingTime; label: string }[] = [
  { value: "NONE", label: "대기 없음" },
  { value: "UNDER_10_MIN", label: "10분 이내" },
  { value: "MIN_10_TO_30", label: "30분 이내" },
  { value: "MIN_30_TO_60", label: "1시간 이내" },
  { value: "OVER_60_MIN", label: "1시간 이상" },
];

export default function ReviewWritePage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const bakeryId = searchParams.get("bakeryId");
  const bakeryName = searchParams.get("bakeryName") || "선택한 빵집";
  const redirect = searchParams.get("redirect") || "/";

  const today = new Date().toISOString().slice(0, 10);

  const [rating, setRating] = useState(5);
  const [content, setContent] = useState("");
  const [visitDate, setVisitDate] = useState(today);
  const [waitingTime, setWaitingTime] = useState<WaitingTime>("NO_WAIT");
  const [images, setImages] = useState<File[]>([]);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isProcessingImages, setIsProcessingImages] = useState(false);

  const parsedBakeryId = useMemo(() => {
    const normalizedBakeryId = bakeryId?.trim() || "";
    const uuidRegex =
      /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

    return uuidRegex.test(normalizedBakeryId) ? normalizedBakeryId : null;
  }, [bakeryId]);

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

  const handleImageChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const selectedFiles = Array.from(e.target.files || []);
    if (!selectedFiles.length) return;

    try {
      setIsProcessingImages(true);

      const remainCount = REVIEW_IMAGE_LIMITS.maxCount - images.length;

      if (remainCount <= 0) {
        throw new Error(
          `이미지는 최대 ${REVIEW_IMAGE_LIMITS.maxCount}장까지 첨부할 수 있습니다.`
        );
      }

      const preparedFiles = await prepareReviewImages(
        selectedFiles.slice(0, remainCount),
        images.length
      );

      setImages((prev) =>
        [...prev, ...preparedFiles].slice(0, REVIEW_IMAGE_LIMITS.maxCount)
      );
    } catch (error) {
      const message =
        error instanceof Error
          ? error.message
          : "이미지 처리 중 오류가 발생했습니다.";
      alert(message);
    } finally {
      setIsProcessingImages(false);
      e.target.value = "";
    }
  };

  const handleRemoveImage = (targetIndex: number) => {
    setImages((prev) => prev.filter((_, index) => index !== targetIndex));
  };

  const handleSubmit = async () => {
    if (!parsedBakeryId) {
      alert("잘못된 접근입니다. bakeryId가 필요합니다.");
      return;
    }

    if (!content.trim()) {
      alert("리뷰 내용을 입력해주세요.");
      return;
    }

    if (!visitDate) {
      alert("방문일을 선택해주세요.");
      return;
    }

    if (!waitingTime) {
      alert("대기 시간을 선택해주세요.");
      return;
    }

    try {
      setIsSubmitting(true);

      const imageUrls = await uploadImagesToCloudinary(images);

      await createReview(parsedBakeryId, {
        rating,
        content: content.trim(),
        visitDate,
        waitingTime,
        purchases: [],
        imageUrls,
      });

      alert("리뷰가 작성되었습니다.");
      window.location.href = redirect;
    } catch (error) {
      console.error("리뷰 작성 실패:", error);

      const message =
        error instanceof Error
          ? error.message
          : "리뷰 작성 중 오류가 발생했습니다.";

      alert(message);
    } finally {
      setIsSubmitting(false);
    }
  };

  if (!parsedBakeryId) {
    return (
      <div className="min-h-screen bg-transparent">
        <Header title="리뷰 작성" />
        <div className="max-w-3xl mx-auto px-4 py-20 text-center text-primary">
          잘못된 접근입니다. bakeryId가 필요합니다.
        </div>
      </div>
    );
  }

  const getStarDisplay = (starIndex: number) => {
    const fullValue = starIndex + 1;

    if (rating >= fullValue) return "full";
    if (rating >= fullValue - 0.5) return "half";
    return "empty";
  };

  return (
    <div className="min-h-screen bg-transparent flex flex-col">
      <Header title="리뷰 작성" />

      <div className="px-4 py-8">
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
                리뷰 작성하기
              </h2>
              <p className="text-sm text-primary/60">{bakeryName}</p>
            </div>

            <div className="space-y-6">
              <div className="space-y-3 border-t-2 border-primary pt-6">
                <div className="flex justify-between text-lg font-black text-primary mb-4">
                  <span>RATING</span>
                  <span>{rating.toFixed(1)}</span>
                </div>

                <div className="flex items-center justify-center gap-2">
                  {[0, 1, 2, 3, 4].map((starIndex) => {
                    const state = getStarDisplay(starIndex);

                    return (
                      <div key={starIndex} className="relative w-8 h-8">
                        <button
                          type="button"
                          onClick={() => setRating(starIndex + 0.5)}
                          className="absolute left-0 top-0 w-1/2 h-full z-20"
                          aria-label={`${starIndex + 0.5}점`}
                        />
                        <button
                          type="button"
                          onClick={() => setRating(starIndex + 1)}
                          className="absolute right-0 top-0 w-1/2 h-full z-20"
                          aria-label={`${starIndex + 1}점`}
                        />
                        <span className="absolute inset-0 text-3xl text-primary/20 select-none">
                          ★
                        </span>

                        {state === "full" && (
                          <span className="absolute inset-0 text-3xl text-primary select-none">
                            ★
                          </span>
                        )}

                        {state === "half" && (
                          <span
                            className="absolute inset-0 text-3xl text-primary select-none overflow-hidden"
                            style={{ width: "40%" }}
                          >
                            ★
                          </span>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>

              <div className="border-b border-dashed border-primary/30 my-4" />

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-2">
                  <label className="text-sm font-bold text-primary">
                    방문일
                  </label>
                  <input
                    type="date"
                    value={visitDate}
                    onChange={(e) => setVisitDate(e.target.value)}
                    max={today}
                    className="w-full h-12 px-4 bg-white border-2 border-primary/20 text-primary outline-none focus:border-primary/40"
                    disabled={isSubmitting || isProcessingImages}
                  />
                </div>

                <div className="space-y-2">
                  <label className="text-sm font-bold text-primary">
                    대기 시간
                  </label>
                  <select
                    value={waitingTime}
                    onChange={(e) =>
                      setWaitingTime(e.target.value as WaitingTime)
                    }
                    className="w-full h-12 px-4 bg-white border-2 border-primary/20 text-primary outline-none focus:border-primary/40"
                    disabled={isSubmitting || isProcessingImages}
                  >
                    {WAITING_TIME_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="border-b border-dashed border-primary/30 my-4" />

              <div className="space-y-3">
                <h3 className="text-lg font-black text-primary uppercase tracking-tighter">
                  Review Message
                </h3>
                <textarea
                  value={content}
                  onChange={(e) => setContent(e.target.value)}
                  placeholder="빵 맛, 분위기, 재방문 의사 등을 자유롭게 남겨주세요."
                  className="w-full min-h-[220px] resize-none bg-white border-2 border-primary/20 rounded-sm px-4 py-4 text-sm text-primary outline-none focus:border-primary/40 leading-relaxed"
                  maxLength={500}
                  disabled={isSubmitting || isProcessingImages}
                />
                <div className="text-right text-[11px] text-primary/40">
                  {content.length} / 500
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
                      최대 {REVIEW_IMAGE_LIMITS.maxCount}장, 각{" "}
                      {REVIEW_IMAGE_LIMITS.maxMb}MB 이하로 자동 압축됩니다
                    </p>
                  </div>
                  <input
                    type="file"
                    accept="image/*"
                    multiple
                    onChange={handleImageChange}
                    className="hidden"
                    disabled={isSubmitting || isProcessingImages}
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
                          disabled={isSubmitting || isProcessingImages}
                        >
                          ✕
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="border-b border-dashed border-primary/30 my-4" />

              <div className="flex gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => navigate(-1)}
                  className="flex-1 py-3 border-2 border-primary/20 text-primary rounded-none font-bold hover:bg-primary/5 transition-colors"
                  disabled={isSubmitting || isProcessingImages}
                >
                  취소
                </button>

                <button
                  type="button"
                  onClick={handleSubmit}
                  disabled={isSubmitting || isProcessingImages}
                  className="flex-[2] py-3 bg-primary text-white rounded-none font-bold hover:bg-primary/90 transition-all disabled:opacity-60"
                >
                  {isProcessingImages
                    ? "이미지 압축 중..."
                    : isSubmitting
                      ? "이미지 업로드 중..."
                      : "리뷰 등록"}
                </button>
              </div>
            </div>
          </div>
        </motion.div>
      </div>
    </div>
  );
}