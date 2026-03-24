import { useNavigate } from "react-router";
import { motion, AnimatePresence } from "motion/react";
import { useState, useEffect, useCallback, useRef } from "react";
import Header from "../components/Header";
import BakeryReviewWriteModal from "../components/BakeryReviewWriteModal";
import { deleteReview, getMyReviews, updateReview } from "../api/Review";
import { apiFetchWithAuth } from "../../shared/auth/apiFetchWithAuth";
import type { Review, WaitingTime } from "../types/Review";
import { useUserStore } from "../../store/User";
import { tokenStorage } from "../../shared/auth/tokenStorage";
import { uploadImagesToCloudinary } from "../../shared/lib/cloudinary";

import { RECOMMEND_ICONS } from "../../utils/recommendAssets";
import { getRandomBreadIcon } from "../../utils/breadAssets";
import { getDisplayNickname } from "../../utils/profileCard";

type MyReviewItem = Review;

export default function ProfilePage() {
  const navigate = useNavigate();

  const user = useUserStore((state) => state.user);
  const clearUser = useUserStore((state) => state.clearUser);

  const [isPageLoading, setIsPageLoading] = useState(true);
  const [myReviews, setMyReviews] = useState<MyReviewItem[]>([]);
  const [deletingReviewId, setDeletingReviewId] = useState<number | null>(null);

  const [page, setPage] = useState(0);
  const [size] = useState(5);
  const [totalPages, setTotalPages] = useState(0);
  const showLegacyPagination = false;

  const [isMenuOpen, setIsMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement | null>(null);

  const [isEditModalOpen, setIsEditModalOpen] = useState(false);
  const [selectedReview, setSelectedReview] = useState<MyReviewItem | null>(
    null
  );

  const [ReviewCount, setReviewCount] = useState(0);

  const moveToLogin = useCallback(() => {
    const currentPath = window.location.pathname + window.location.search;
    sessionStorage.setItem("loginRedirect", currentPath);
    navigate(`/login?redirect=${encodeURIComponent(currentPath)}`, {
      replace: true,
    });
  }, [navigate]);

  const loadMyReviews = useCallback(
    async (targetPage: number) => {
      try {
        const reviewPage = await getMyReviews(targetPage, size);
        setMyReviews(reviewPage.content);
        setTotalPages(reviewPage.totalPages);
        setReviewCount(reviewPage.totalElements ?? reviewPage.content.length);
      } catch (error) {
        console.error("내 리뷰 목록 조회 실패:", error);

        if (
          error instanceof Error &&
          error.message.includes("로그인이 필요합니다")
        ) {
          clearUser();
          moveToLogin();
          return;
        }

        setMyReviews([]);
        setTotalPages(0);
      }
    },
    [clearUser, moveToLogin, size]
  );

  useEffect(() => {
    const initPage = async () => {
      try {
        setIsPageLoading(true);

        const loggedIn = tokenStorage.isLoggedIn();

        if (!loggedIn) {
          moveToLogin();
          return;
        }

        await loadMyReviews(page);
      } finally {
        setIsPageLoading(false);
      }
    };

    void initPage();
  }, [page, loadMyReviews, moveToLogin]);

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (!menuRef.current) return;
      if (!menuRef.current.contains(event.target as Node)) {
        setIsMenuOpen(false);
      }
    };

    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const handleEditReview = (review: MyReviewItem) => {
    setSelectedReview(review);
    setIsEditModalOpen(true);
  };

  const handleEditSubmit = async (payload: {
    rating: number;
    content: string;
    visitDate: string;
    waitingTime: WaitingTime;
    existingImageUrls: string[];
    newImages: File[];
  }) => {
    if (!selectedReview) return;

    const uploadedNewImageUrls = await uploadImagesToCloudinary(
      payload.newImages
    );

    const updated = await updateReview(selectedReview.reviewId, {
      rating: payload.rating,
      content: payload.content,
      visitDate: payload.visitDate,
      waitingTime: payload.waitingTime,
      purchases: selectedReview.purchases ?? [],
      imageUrls: [...payload.existingImageUrls, ...uploadedNewImageUrls],
    });

    setMyReviews((prev) =>
      prev.map((review) =>
        review.reviewId === selectedReview.reviewId ? updated : review
      )
    );
  };

  const handleDeleteReview = async (reviewId: number) => {
    const confirmed = window.confirm("리뷰를 삭제하시겠습니까?");
    if (!confirmed) return;

    try {
      setDeletingReviewId(reviewId);

      await deleteReview(reviewId);

      const nextItems = myReviews.filter(
        (review) => review.reviewId !== reviewId
      );

      if (nextItems.length === 0 && page > 0) {
        setPage((prev) => prev - 1);
      } else {
        await loadMyReviews(page);
      }

      alert("리뷰가 삭제되었습니다.");
    } catch (error) {
      console.error("리뷰 삭제 실패:", error);

      if (
        error instanceof Error &&
        error.message.includes("로그인이 필요합니다")
      ) {
        clearUser();
        moveToLogin();
        return;
      }

      alert("리뷰 삭제 중 오류가 발생했습니다.");
    } finally {
      setDeletingReviewId(null);
    }
  };

  const handleLogout = () => {
    const confirmed = window.confirm("로그아웃 하시겠습니까?");
    if (!confirmed) return;

    try {
      clearUser();
      sessionStorage.removeItem("loginRedirect");
      setIsMenuOpen(false);
      alert("로그아웃되었습니다.");
      navigate("/login", { replace: true });
    } catch (error) {
      console.error("로그아웃 실패:", error);
      alert("로그아웃 도중 문제가 발생했습니다.");
    }
  };

  const handleWithdraw = async () => {
    const confirmed = window.confirm(
      "정말 탈퇴하시겠습니까?\n탈퇴 후 계정을 되돌릴 수 없습니다."
    );
    if (!confirmed) return;

    try {
      // 카카오 연결 끊기 시도 (무시되어도 진행)
      if (window.Kakao?.isInitialized?.()) {
        try {
          await new Promise<void>((resolve) => {
            window.Kakao.API.request({
              url: "/v1/user/unlink",
              success: () => resolve(),
              fail: () => resolve(), // 실패해도 뮸시하고 진행
            });
          });
        } catch (_) {
          // 무시
        }
      }

      const response = await apiFetchWithAuth("/api/v1/users/me", {
        method: "DELETE",
      });

      if (response.status === 401) {
        clearUser();
        moveToLogin();
        return;
      }

      if (response.status === 404) {
        clearUser();
        alert("사용자 정보를 찾을 수 없습니다.");
        navigate("/login", { replace: true });
        return;
      }

      if (!response.ok) {
        throw new Error("회원 탈퇴 실패");
      }

      clearUser();
      sessionStorage.removeItem("loginRedirect");
      setIsMenuOpen(false);
      alert("회원 탈퇴가 완료되었습니다.");
      navigate("/login", { replace: true });
    } catch (error) {
      console.error("회원 탈퇴 실패:", error);
      alert("회원 탈퇴 처리 중 오류가 발생했습니다.");
    }
  };

  const getReviewIcon = (review: MyReviewItem): string => {
    if (RECOMMEND_ICONS.length === 0) return "";
    // Use reviewId as a stable seed so the image doesn't change on re-render
    const seed = typeof review.reviewId === "number" ? review.reviewId : 0;
    return RECOMMEND_ICONS[seed % RECOMMEND_ICONS.length];
  };

  const displayNickname = getDisplayNickname(user?.nickname);
  const avatarIcon = getRandomBreadIcon(user?.userId ?? 1);

  if (isPageLoading) {
    return (
      <div className="min-h-screen bg-transparent">
        <Header title="내 프로필" />
        <div className="max-w-4xl mx-auto px-4 py-20 flex items-center justify-center">
          <p className="text-primary">내 리뷰 정보를 불러오는 중...</p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-transparent flex flex-col">
      <Header title="내 프로필" />

      <div className="flex-1 overflow-y-auto px-6 py-6">
        <div className="max-w-4xl mx-auto w-full space-y-6">
          <motion.div
            initial={{ y: -20, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            className="bg-white backdrop-blur-sm rounded-lg p-5 border-2 border-primary/50 mb-8 relative group"
          >
          <div className="flex items-center gap-5">
            <div className="w-20 h-20 bg-white border-2 border-primary/20 rounded-full flex items-center justify-center p-2 overflow-hidden shrink-0">
              <img
                src={avatarIcon}
                alt="avatar"
                className="w-full h-full object-contain"
              />
            </div>

            <div className="flex-1">
              <h3 className="text-2xl font-bold text-primary">
                {displayNickname}
              </h3>
            </div>

            <div className="flex items-center gap-4">
              <div
                className="text-right flex flex-col items-center"
              >
                <div className="text-xs font-bold text-primary mb-1">내 리뷰</div>
                <div className="text-xl font-black text-primary">{ReviewCount}</div>
              </div>
              <div className="relative" ref={menuRef}>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    setIsMenuOpen((prev) => !prev);
                  }}
                  className="w-10 h-10 rounded-full border border-primary/20 text-primary hover:bg-primary/5 transition-colors flex items-center justify-center text-xl shrink-0 bg-white"
                  aria-label="프로필 메뉴 열기"
                >
                  ⋯
                </button>

                {isMenuOpen && (
                  <div className="absolute right-0 top-12 w-24 bg-white border border-primary/20 rounded-md shadow-md z-20 overflow-hidden" onClick={(e) => e.stopPropagation()}>
                    <button
                      type="button"
                      onClick={handleLogout}
                      className="w-full px-4 py-3 text-left text-sm text-primary hover:bg-primary/5 transition-colors"
                    >
                      로그아웃
                    </button>
                    <button
                      type="button"
                      onClick={handleWithdraw}
                      className="w-full px-4 py-3 text-left text-sm text-red-500 hover:bg-red-50 transition-colors border-t border-primary/10"
                    >
                      회원 탈퇴
                    </button>
                  </div>
                )}
              </div>
            </div>
          </div>
        </motion.div>

        <div className="flex items-center justify-between mb-4 mt-10">
          <h3 className="font-bold text-primary">내가 작성한 리뷰</h3>
          <span className="text-xs text-primary">{myReviews.length} ITEMS</span>
        </div>

        {myReviews.length === 0 ? (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            className="text-center py-12"
          >
            <p className="p-4 text-center text-primary/40 text-md">작성한 리뷰가 없습니다</p>
          </motion.div>
        ) : (
          <>
            <div className="space-y-6">
              <AnimatePresence mode="wait">
                <motion.div
                  key={page}
                  initial={{ opacity: 0, x: 10 }}
                  animate={{ opacity: 1, x: 0 }}
                  exit={{ opacity: 0, x: -10 }}
                  className="space-y-6"
                >
                  {myReviews.map((review, index) => (
                    <motion.div
                      key={review.reviewId}
                      initial={{ opacity: 0, y: 10 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ delay: index * 0.05 }}
                      className="relative group"
                    >
                      <div className="flex items-stretch min-h-[120px] drop-shadow-sm group-hover:drop-shadow-lg transition-all">
                        <div
                          className="w-3 shrink-0"
                          style={{
                            backgroundColor: "white",
                            WebkitMaskImage:
                              "radial-gradient(circle at 0 10px, transparent 4px, black 5px)",
                            WebkitMaskSize: "12px 20px",
                            WebkitMaskRepeat: "repeat-y",
                          }}
                        />
                        <div className="flex-1 bg-white px-6 py-4 flex flex-col justify-between">
                          <div className="flex justify-between items-start">
                            <div className="flex gap-4">
                              <div className="text-4xl self-center group-hover:scale-110 transition-transform">
                                {getReviewIcon(review)
                                  ? <img src={getReviewIcon(review)} alt="bakery-icon" className="w-12 h-12 object-contain" />
                                  : "🧁"
                                }
                              </div>

                              <div>
                                <div className="flex items-center gap-2 mb-1">
                                  <h4 className="font-bold text-lg text-primary tracking-tight">
                                    {review.bakeryName ||
                                      `빵집 ID: ${review.bakeryId ?? "-"}`}
                                  </h4>
                                  <span className="text-[10px] px-1.5 py-0.5 border border-primary/30 text-primary/40 font-mono">
                                    NO.
                                    {String(index + 1 + page * size).padStart(
                                      4,
                                      "0"
                                    )}
                                  </span>
                                </div>

                                <p className="text-xs text-primary/60">
                                  {review.createdAt
                                    ? new Date(
                                      review.createdAt
                                    ).toLocaleDateString("ko-KR")
                                    : "작성일 정보 없음"}
                                </p>

                                {review.visitDate && (
                                  <p className="text-xs text-primary/50 mt-1">
                                    방문일 · {review.visitDate}
                                  </p>
                                )}
                              </div>
                            </div>

                            <div className="text-right">
                              <div className="text-primary text-lg">
                                ★ {Number(review.rating).toFixed(1)}
                              </div>
                            </div>
                          </div>

                          <div className="mt-4">
                            <p className="text-sm text-primary/80 leading-relaxed whitespace-pre-wrap">
                              {review.comment}
                            </p>
                          </div>

                          {!!review.images?.length && (
                            <div className="flex gap-2 overflow-x-auto mt-4">
                              {review.images.map((imageUrl, imageIndex) => (
                                <img
                                  key={`${review.reviewId}-${imageIndex}`}
                                  src={imageUrl}
                                  alt={`review-${review.reviewId}-${imageIndex}`}
                                  className="w-20 h-20 rounded-md object-cover border border-primary/10 shrink-0"
                                />
                              ))}
                            </div>
                          )}

                          <div className="mt-4 pt-3 border-t-2 border-dashed border-primary/20 flex items-center justify-between">
                            <span className="text-xs text-primary uppercase tracking-wider">
                              [MY REVIEW]
                            </span>

                            <div className="flex gap-2">
                              <button
                                onClick={() => handleEditReview(review)}
                                className="px-3 py-1.5 text-xs font-bold border border-primary/20 text-primary hover:bg-primary/5 rounded-md transition-colors"
                              >
                                수정
                              </button>

                              <button
                                onClick={() =>
                                  handleDeleteReview(review.reviewId)
                                }
                                disabled={deletingReviewId === review.reviewId}
                                className="px-3 py-1.5 text-xs font-bold border border-red-200 text-red-500 hover:bg-red-50 rounded-md transition-colors disabled:opacity-60"
                              >
                                {deletingReviewId === review.reviewId
                                  ? "삭제 중..."
                                  : "삭제"}
                              </button>
                            </div>
                          </div>
                        </div>
                        <div
                          className="w-3 shrink-0"
                          style={{
                            backgroundColor: "white",
                            WebkitMaskImage:
                              "radial-gradient(circle at 12px 10px, transparent 4px, black 5px)",
                            WebkitMaskSize: "12px 20px",
                            WebkitMaskRepeat: "repeat-y",
                          }}
                        />
                      </div>
                    </motion.div>
                  ))}
                </motion.div>
              </AnimatePresence>
            </div>

            {showLegacyPagination && totalPages > 1 && (
              <div className="flex items-center justify-center gap-3 mt-8">
                <button
                  type="button"
                  onClick={() => setPage((prev) => Math.max(prev - 1, 0))}
                  disabled={page === 0}
                  className="px-4 py-2 text-sm font-bold border border-primary/20 text-primary rounded-md disabled:opacity-40"
                >
                  이전
                </button>

                <span className="text-sm text-primary">
                  {page + 1} / {Math.max(totalPages, 1)}
                </span>

                <button
                  type="button"
                  onClick={() =>
                    setPage((prev) => Math.min(prev + 1, totalPages - 1))
                  }
                  disabled={page >= totalPages - 1}
                  className="px-4 py-2 text-sm font-bold border border-primary/20 text-primary rounded-md disabled:opacity-40"
                >
                  다음
                </button>
              </div>
            )}

            {totalPages > 1 && (
              <div className="flex items-center justify-center gap-2 py-8">
                <button
                  type="button"
                  onClick={() => setPage((prev) => Math.max(prev - 1, 0))}
                  disabled={page === 0}
                  className="w-8 h-8 rounded-lg border-2 border-primary/20 text-primary/40 hover:border-primary hover:text-primary disabled:opacity-20 transition-all text-sm font-bold"
                >
                  ì´ì „
                </button>
                {Array.from({ length: totalPages }, (_, index) => index + 1).map(
                  (pageNumber) => (
                    <button
                      key={pageNumber}
                      type="button"
                      onClick={() => setPage(pageNumber - 1)}
                      className={`w-8 h-8 rounded-lg border-2 text-sm font-bold transition-all ${
                        page === pageNumber - 1
                          ? "border-primary bg-primary text-white"
                          : "border-primary/20 text-primary/40 hover:border-primary hover:text-primary"
                      }`}
                    >
                      {pageNumber}
                    </button>
                  )
                )}
                <button
                  type="button"
                  onClick={() =>
                    setPage((prev) => Math.min(prev + 1, totalPages - 1))
                  }
                  disabled={page >= totalPages - 1}
                  className="w-8 h-8 rounded-lg border-2 border-primary/20 text-primary/40 hover:border-primary hover:text-primary disabled:opacity-20 transition-all text-sm font-bold"
                >
                  ë‹¤ìŒ
                </button>
              </div>
            )}

          </>
        )}
        </div>
      </div>

      <BakeryReviewWriteModal
        isOpen={isEditModalOpen}
        onClose={() => {
          setIsEditModalOpen(false);
          setSelectedReview(null);
        }}
        bakeryName={selectedReview?.bakeryName ?? "선택한 빵집"}
        mode="edit"
        initialReview={{
          rating: selectedReview?.rating,
          comment: selectedReview?.comment,
          visitDate: selectedReview?.visitDate ?? null,
          waitingTime:
            (selectedReview?.waitingTime as WaitingTime | null) ?? "NONE",
          imageUrls: selectedReview?.images ?? [],
        }}
        onSubmit={handleEditSubmit}
      />
    </div>
  );
}
