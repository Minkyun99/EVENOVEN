// components/BakeryDetailModal.tsx

"use client";

import { motion, AnimatePresence } from "motion/react";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";

interface Review {
  id: number;
  username: string;
  rating: number;
  comment: string;
  date: string;
  images?: string[];
}

interface BakeryDetailModalProps {
  isOpen: boolean;
  onClose: () => void;
  bakery: {
    name: string;
    address: string;
    rating: number;
    specialty: string;
    hours?: string;
    phone?: string;
    waitingTime?: { [key: string]: string };
    tags?: string[];
  } | null;
}

const mockReviews: Review[] = [
  {
    id: 1,
    username: "빵순이123",
    rating: 5,
    comment: "정말 맛있어요! 크로와상이 바삭하고 버터향이 좋아요.",
    date: "2026.02.20",
    images: ["https://images.unsplash.com/photo-1555507036-ab1f4038808a?q=80&w=200", "🥐"],
  },
  {
    id: 2,
    username: "맛집탐방가",
    rating: 5,
    comment: "여기 소금빵 진짜 최고입니다! 꼭 먹어보세요!",
    date: "2026.02.15",
    images: ["https://images.unsplash.com/photo-1509440159596-0249088772ff?q=80&w=200"],
  },
];

export default function BakeryDetailModal({ isOpen, onClose, bakery }: BakeryDetailModalProps) {
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
    if (isOpen) {
      document.body.style.overflow = "hidden"; // 배경 스크롤 방지
    } else {
      document.body.style.overflow = "unset";
    }
    return () => {
      document.body.style.overflow = "unset";
    };
  }, [isOpen]);

  // SSR 환경에서의 하이드레이션 오류 방지
  if (!mounted) return null;

  // 모달 UI 정의
  const modalContent = (
    <AnimatePresence>
      {isOpen && bakery && (
        /* 최상위 컨테이너: 브라우저 전체 화면 기준(fixed inset-0) */
        <div className="fixed inset-0 z-[9999] flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm">

          {/* 뒷배경 오버레이 (클릭 시 닫힘) */}
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            className="absolute inset-0 cursor-pointer"
          />

          {/* 모달 본체 (영수증 디자인) */}
          <motion.div
            initial={{ opacity: 0, y: 50, scale: 0.95 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 50, scale: 0.95 }}
            /* max-h-[90vh]로 화면 높이의 90% 이내로 제한하고 내부 스크롤 부여 */
            className="relative w-full max-w-lg max-h-[90vh] bg-[#f9f9f9] shadow-2xl flex flex-col text-[#333] overflow-hidden"
            style={{ filter: "drop-shadow(0 20px 25px rgba(0,0,0,0.2))" }}
          >
            {/* 상단 닫기 버튼 (스크롤 고정) */}
            <button
              onClick={onClose}
              className="absolute top-4 right-4 z-50 p-1 text-primary/40 hover:text-black transition-colors"
            >
              <span className="text-2xl font-light">✕</span>
            </button>

            {/* 내부 스크롤 가능한 컨텐츠 영역 */}
            <div className="flex-1 overflow-y-auto px-6 py-10 sm:px-10 scrollbar-hide">

              {/* 영수증 헤더 */}
              <div className="text-center mb-8">
                <p className="text-[10px] font-bold tracking-[0.4em] text-primary/50 mb-3 uppercase">*** Bakery Receipt ***</p>
                <h2 className="text-3xl font-black text-primary mb-6 tracking-tight">{bakery.name}</h2>

                {/* 지도 영역 (임시) */}
                <div className="relative w-full h-44 bg-gray-100 rounded-sm overflow-hidden border border-gray-200 mb-2">
                  <div className="absolute inset-0 flex items-center justify-center">
                    <span className="text-gray-400 text-xs font-medium">Kakao Map Loading...</span>
                  </div>
                  <div id="modal-map" className="w-full h-full"></div>
                </div>
              </div>

              <div className="space-y-6">
                {/* INFO 섹션 */}
                <div className="space-y-3 border-t-2 border-primary pt-6">
                  <div className="flex justify-between text-lg font-black text-primary mb-4">
                    <span>INFO</span>
                    <span>DETAILS</span>
                  </div>
                  <div className="flex justify-between text-sm leading-snug">
                    <span className="font-bold text-primary shrink-0 mr-8 italic uppercase">Address</span>
                    <span className="text-right text-primary font-medium">{bakery.address}</span>
                  </div>
                  <div className="flex justify-between text-sm">
                    <span className="font-bold text-primary italic uppercase">Phone</span>
                    <span className="text-primary font-medium">{bakery.phone || "02-123-4567"}</span>
                  </div>
                  <div className="flex justify-between text-sm">
                    <span className="font-bold text-primary italic uppercase">Hours</span>
                    <span className="text-primary font-medium">{bakery.hours || "09:00 - 21:00"}</span>
                  </div>
                </div>

                <div className="border-b border-dashed border-primary/30 my-4" />

                {/* 웨이팅 시간 */}
                <div>
                  <h3 className="text-lg font-black text-primary mb-4 uppercase tracking-tighter">Waiting Time</h3>
                  <div className="grid grid-cols-2 gap-4">
                    {Object.entries(bakery.waitingTime || { "평일": "15분", "주말": "40분" }).map(([day, time]) => (
                      <div key={day} className="flex flex-col border-l-2 border-primary/20 pl-4">
                        <span className="text-xs font-bold text-primary/60">{day}</span>
                        <span className="text-md mt-1 text-primary">{time}</span>
                      </div>
                    ))}
                  </div>
                </div>

                {/* 리뷰 섹션 */}

                <div className="pb-4 space-y-3 border-t-2 border-primary pt-6 mt-8">
                  <h3 className="text-lg font-black text-primary mt-4 mb-4 uppercase tracking-tighter">Customer Reviews</h3>
                  <div className="space-y-8">
                    {mockReviews.map((review) => (
                      <div key={review.id} className="group">
                        <div className="flex justify-between items-center mb-2">
                          <span className="font-bold text-primary border-b border-primary/20">{review.username}</span>
                          <span className="text-xs font-bold text-primary">★ {review.rating}.0</span>
                        </div>
                        <p className="text-sm text-primary/80 leading-relaxed mb-4">
                          {review.comment}
                        </p>

                        {/* 리뷰 이미지 */}
                        {review.images && review.images.length > 0 && (
                          <div className="flex gap-2 overflow-x-auto pb-2 scrollbar-hide">
                            {review.images.map((img, i) => (
                              <div key={i} className="shrink-0 w-20 h-20 bg-white border border-primary/10 rounded flex items-center justify-center overflow-hidden">
                                {img.startsWith('http') ? (
                                  <img src={img} alt="review" className="w-full h-full object-cover" />
                                ) : (
                                  <span className="text-2xl">{img}</span>
                                )}
                              </div>
                            ))}
                          </div>
                        )}
                        <p className="text-[10px] text-gray-400 mt-2">{review.date}</p>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );

  // 최종 결과물을 document.body에 직접 연결
  return createPortal(modalContent, document.body);
}