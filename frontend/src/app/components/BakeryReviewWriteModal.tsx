"use client";

import { motion, AnimatePresence } from "motion/react";
import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import {
  prepareReviewImages,
  REVIEW_IMAGE_LIMITS,
} from "../../shared/lib/reviewImage";
import type { WaitingTime } from "../../types/Review";

interface InitialReviewData {
  rating?: number;
  comment?: string;
  visitDate?: string | null;
  waitingTime?: WaitingTime | null;
  imageUrls?: string[];
}

interface BakeryReviewWriteModalProps {
  isOpen: boolean;
  onClose: () => void;
  bakeryName?: string;
  mode?: "create" | "edit";
  initialReview?: InitialReviewData;
  onSubmit?: (payload: {
    rating: number;
    content: string;
    visitDate: string;
    waitingTime: WaitingTime;
    existingImageUrls: string[];
    newImages: File[];
  }) => Promise<void> | void;
}

const WAITING_TIME_OPTIONS: { value: WaitingTime; label: string }[] = [
  { value: "NONE", label: "대기 없음" },
  { value: "UNDER_10_MIN", label: "10분 이내" },
  { value: "MIN_10_TO_30", label: "30분 이내" },
  { value: "MIN_30_TO_60", label: "1시간 이내" },
  { value: "OVER_60_MIN", label: "1시간 이상" },
];

export default function BakeryReviewWriteModal({
  isOpen,
  onClose,
  bakeryName = "선택한 빵집",
  mode = "create",
  initialReview,
  onSubmit,
}: BakeryReviewWriteModalProps) {
  const today = new Date().toISOString().slice(0, 10);

  const [mounted, setMounted] = useState(false);
  const [rating, setRating] = useState(5);
  const [content, setContent] = useState("");
  const [visitDate, setVisitDate] = useState(today);
  const [waitingTime, setWaitingTime] = useState<WaitingTime>("NO_WAIT");
  const [images, setImages] = useState<File[]>([]);
  const [existingImageUrls, setExistingImageUrls] = useState<string[]>([]);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isProcessingImages, setIsProcessingImages] = useState(false);

  useEffect(() => {
    setMounted(true);
    return () => setMounted(false);
  }, []);

  useEffect(() => {
    if (!isOpen) return;

    setRating(initialReview?.rating ?? 5);
    setContent(initialReview?.comment ?? "");
    setVisitDate(initialReview?.visitDate ?? today);
    setWaitingTime(initialReview?.waitingTime ?? "NO_WAIT");
    setImages([]);
    setExistingImageUrls(initialReview?.imageUrls ?? []);
  }, [isOpen, initialReview, today]);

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

      const currentCount = existingImageUrls.length + images.length;
      const remainCount = REVIEW_IMAGE_LIMITS.maxCount - currentCount;

      if (remainCount <= 0) {
        throw new Error(
          `이미지는 최대 ${REVIEW_IMAGE_LIMITS.maxCount}장까지 첨부할 수 있습니다.`
        );
      }

      const preparedFiles = await prepareReviewImages(
        selectedFiles.slice(0, remainCount),
        currentCount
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

  const handleRemoveNewImage = (targetIndex: number) => {
    setImages((prev) => prev.filter((_, index) => index !== targetIndex));
  };

  const handleRemoveExistingImage = (targetIndex: number) => {
    setExistingImageUrls((prev) =>
      prev.filter((_, index) => index !== targetIndex)
    );
  };

  const handleSubmit = async () => {
    if (!content.trim()) {
      alert("리뷰 내용을 입력해주세요.");
      return;
    }

    if (!visitDate) {
      alert("방문일을 선택해주세요.");
      return;
    }

    try {
      setIsSubmitting(true);

      await onSubmit?.({
        rating,
        content: content.trim(),
        visitDate,
        waitingTime,
        existingImageUrls,
        newImages: images,
      });

      onClose();
    } catch (error) {
      console.error(error);
      const message =
        error instanceof Error ? error.message : "리뷰 처리에 실패했습니다.";
      alert(message);
    } finally {
      setIsSubmitting(false);
    }
  };

  if (!mounted) return null;

  return createPortal(
    <AnimatePresence>
      {isOpen && (
        <motion.div
          className="fixed inset-0 z-[9999] flex items-center justify-center bg-black/45 px-4"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
        >
          <motion.div
            initial={{ opacity: 0, y: 20, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 12, scale: 0.98 }}
            transition={{ duration: 0.18 }}
            className="relative w-full max-w-2xl bg-[#f9f9f9] shadow-2xl text-[#333] overflow-hidden max-h-[90vh] overflow-y-auto"
          >
            <div className="px-6 py-8 sm:px-10">
              <div className="text-center mb-8">
                <p className="text-[10px] font-bold tracking-[0.4em] text-primary/50 mb-3 uppercase">
                  *** Review Receipt ***
                </p>
                <h2 className="text-3xl font-black text-primary mb-2 tracking-tight">
                  {mode === "edit" ? "리뷰 수정하기" : "리뷰 작성하기"}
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
                      const fullValue = starIndex + 1;
                      const isFull = rating >= fullValue;
                      const isHalf =
                        rating < fullValue && rating >= fullValue - 0.5;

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
                          {isFull && (
                            <span className="absolute inset-0 text-3xl text-primary select-none">
                              ★
                            </span>
                          )}
                          {isHalf && (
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
                    className="w-full min-h-[180px] resize-none bg-white border-2 border-primary/20 rounded-sm px-4 py-4 text-sm text-primary outline-none focus:border-primary/40 leading-relaxed"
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

                  {existingImageUrls.length > 0 && (
                    <div className="space-y-2">
                      <p className="text-xs font-bold text-primary/60">
                        기존 이미지
                      </p>
                      <div className="flex gap-3 overflow-x-auto pb-2">
                        {existingImageUrls.map((url, index) => (
                          <div
                            key={`${url}-${index}`}
                            className="relative shrink-0"
                          >
                            <div className="w-24 h-24 bg-white border border-primary/10 rounded overflow-hidden">
                              <img
                                src={url}
                                alt={`existing-${index}`}
                                className="w-full h-full object-cover"
                              />
                            </div>
                            <button
                              type="button"
                              onClick={() => handleRemoveExistingImage(index)}
                              className="absolute -top-2 -right-2 w-6 h-6 rounded-full bg-black text-white text-xs flex items-center justify-center"
                              disabled={isSubmitting || isProcessingImages}
                            >
                              ✕
                            </button>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {previewUrls.length > 0 && (
                    <div className="space-y-2">
                      <p className="text-xs font-bold text-primary/60">
                        새로 추가한 이미지
                      </p>
                      <div className="flex gap-3 overflow-x-auto pb-2">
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
                              onClick={() => handleRemoveNewImage(index)}
                              className="absolute -top-2 -right-2 w-6 h-6 rounded-full bg-black text-white text-xs flex items-center justify-center"
                              disabled={isSubmitting || isProcessingImages}
                            >
                              ✕
                            </button>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>

                <div className="border-b border-dashed border-primary/30 my-4" />

                <div className="flex gap-3 pt-2">
                  <button
                    type="button"
                    onClick={onClose}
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
                      ? "처리 중..."
                      : mode === "edit"
                      ? "리뷰 수정"
                      : "리뷰 등록"}
                  </button>
                </div>
              </div>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>,
    document.body
  );
}