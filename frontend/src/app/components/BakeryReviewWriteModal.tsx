// components/BakeryReviewWriteModal.tsx

"use client";

import { motion, AnimatePresence } from "motion/react";
import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";

interface InitialReviewData {
  rating?: number;
  comment?: string;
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
    comment: string;
    images: File[];
  }) => Promise<void> | void;
}

export default function BakeryReviewWriteModal({
  isOpen,
  onClose,
  bakeryName = "선택한 빵집",
  mode = "create",
  initialReview,
  onSubmit,
}: BakeryReviewWriteModalProps) {
  const [mounted, setMounted] = useState(false);
  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState("");
  const [images, setImages] = useState<File[]>([]);
  const [existingImageUrls, setExistingImageUrls] = useState<string[]>([]);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    setMounted(true);

    if (isOpen) {
      document.body.style.overflow = "hidden";
    } else {
      document.body.style.overflow = "unset";
    }

    return () => {
      document.body.style.overflow = "unset";
    };
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) return;

    if (mode === "edit" && initialReview) {
      setRating(initialReview.rating ?? 5);
      setComment(initialReview.comment ?? "");
      setExistingImageUrls(initialReview.imageUrls ?? []);
      setImages([]);
      return;
    }

    setRating(5);
    setComment("");
    setImages([]);
    setExistingImageUrls([]);
  }, [isOpen, mode, initialReview]);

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

  const handleImageChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const selectedFiles = Array.from(e.target.files || []);
    if (!selectedFiles.length) return;

    setImages((prev) => [...prev, ...selectedFiles].slice(0, 5));
    e.target.value = "";
  };

  const handleRemoveNewImage = (targetIndex: number) => {
    setImages((prev) => prev.filter((_, index) => index !== targetIndex));
  };

  const handleRemoveExistingImage = (targetIndex: number) => {
    setExistingImageUrls((prev) =>
      prev.filter((_, index) => index !== targetIndex)
    );
  };

  const resetForm = () => {
    setRating(5);
    setComment("");
    setImages([]);
    setExistingImageUrls([]);
  };

  const handleSubmit = async () => {
    if (!comment.trim()) {
      alert("리뷰 내용을 입력해주세요.");
      return;
    }

    try {
      setIsSubmitting(true);

      if (onSubmit) {
        await onSubmit({
          rating,
          comment: comment.trim(),
          images,
        });
      }

      alert(mode === "edit" ? "리뷰가 수정되었습니다." : "리뷰가 작성되었습니다.");
      resetForm();
      onClose();
    } catch (error) {
      console.error(`리뷰 ${mode === "edit" ? "수정" : "작성"} 실패:`, error);
      alert(
        mode === "edit"
          ? "리뷰 수정 중 오류가 발생했습니다."
          : "리뷰 작성 중 오류가 발생했습니다."
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  if (!mounted) return null;

  const title = mode === "edit" ? "리뷰 수정하기" : "리뷰 작성하기";
  const submitLabel = isSubmitting
    ? mode === "edit"
      ? "수정 중..."
      : "작성 중..."
    : mode === "edit"
    ? "리뷰 수정"
    : "리뷰 등록";

  const modalContent = (
    <AnimatePresence>
      {isOpen && (
        <div className="fixed inset-0 z-[9999] flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm">
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            className="absolute inset-0 cursor-pointer"
          />

          <motion.div
            initial={{ opacity: 0, y: 50, scale: 0.95 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 50, scale: 0.95 }}
            className="relative w-full max-w-lg max-h-[90vh] bg-[#f9f9f9] shadow-2xl flex flex-col text-[#333] overflow-hidden"
            style={{ filter: "drop-shadow(0 20px 25px rgba(0,0,0,0.2))" }}
          >
            <button
              onClick={onClose}
              className="absolute top-4 right-4 z-50 p-1 text-primary/40 hover:text-black transition-colors"
            >
              <span className="text-2xl font-light">✕</span>
            </button>

            <div className="flex-1 overflow-y-auto px-6 py-10 sm:px-10 scrollbar-hide">
              <div className="text-center mb-8">
                <p className="text-[10px] font-bold tracking-[0.4em] text-primary/50 mb-3 uppercase">
                  *** Review Receipt ***
                </p>
                <h2 className="text-3xl font-black text-primary mb-2 tracking-tight">
                  {title}
                </h2>
                <p className="text-sm text-primary/60">{bakeryName}</p>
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
                    className="w-full min-h-[180px] resize-none bg-white border-2 border-primary/20 rounded-sm px-4 py-4 text-sm text-primary outline-none focus:border-primary/40 leading-relaxed"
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

                  {existingImageUrls.length > 0 && (
                    <div className="space-y-2">
                      <p className="text-xs font-bold text-primary/60">
                        기존 이미지
                      </p>
                      <div className="flex gap-3 overflow-x-auto pb-2 scrollbar-hide">
                        {existingImageUrls.map((url, index) => (
                          <div
                            key={`${url}-${index}`}
                            className="relative shrink-0"
                          >
                            <div className="w-24 h-24 bg-white border border-primary/10 rounded overflow-hidden">
                              <img
                                src={url}
                                alt={`existing-preview-${index}`}
                                className="w-full h-full object-cover"
                              />
                            </div>
                            <button
                              type="button"
                              onClick={() => handleRemoveExistingImage(index)}
                              className="absolute -top-2 -right-2 w-6 h-6 rounded-full bg-black text-white text-xs flex items-center justify-center"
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
                              onClick={() => handleRemoveNewImage(index)}
                              className="absolute -top-2 -right-2 w-6 h-6 rounded-full bg-black text-white text-xs flex items-center justify-center"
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
                  >
                    취소
                  </button>

                  <button
                    type="button"
                    onClick={handleSubmit}
                    disabled={isSubmitting}
                    className="flex-[2] py-3 bg-primary text-white rounded-none font-bold hover:bg-primary/90 transition-all disabled:opacity-60"
                  >
                    {submitLabel}
                  </button>
                </div>
              </div>
            </div>
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );

  return createPortal(modalContent, document.body);
}