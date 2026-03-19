import { useNavigate } from "react-router";
import { motion } from "motion/react";
import { useState, useEffect } from "react";
import { useUserStore } from "../../store/User";
import { tokenStorage } from "../../shared/auth/tokenStorage";
import Header from "../components/Header";
import { fetchMe } from "../api/Auth";
import { deleteReview } from "../api/Review";

type MyReviewItem = {
  reviewId: number;
  bakeryId?: number;
  bakeryName?: string;
  userId?: number;
  nickname?: string;
  rating: number;
  comment: string;
  createdAt?: string;
};

export default function ProfilePage() {
  const navigate = useNavigate();

  const user = useUserStore((state) => state.user);
  const setUser = useUserStore((state) => state.setUser);
  const clearUser = useUserStore((state) => state.clearUser);
  const isAuthLoading = useUserStore((state) => state.isAuthLoading);
  const setIsAuthLoading = useUserStore((state) => state.setIsAuthLoading);

  const [nickname, setNickname] = useState("달달한 단팥빵");
  const [isEditingNickname, setIsEditingNickname] = useState(false);
  const [notifications, setNotifications] = useState(true);

  const [myReviews, setMyReviews] = useState<MyReviewItem[]>([]);
  const [isReviewLoading, setIsReviewLoading] = useState(false);
  const [deletingReviewId, setDeletingReviewId] = useState<number | null>(null);

  useEffect(() => {
    const checkAuth = async () => {
      try {
        setIsAuthLoading(true);

        const loggedIn = tokenStorage.isLoggedIn();

        if (!loggedIn) {
          navigate(
            `/login?redirect=${encodeURIComponent(
              window.location.pathname + window.location.search
            )}`,
            { replace: true }
          );
          return;
        }

        const me = await fetchMe();

        if (!me) {
          clearUser();
          navigate(
            `/login?redirect=${encodeURIComponent(
              window.location.pathname + window.location.search
            )}`,
            { replace: true }
          );
          return;
        }

        setUser(me);

        if (me.nickname) {
          setNickname(me.nickname);
        } else if (me.username) {
          setNickname(me.username);
        }
      } catch (error) {
        console.error("프로필 사용자 정보 조회 실패:", error);
        clearUser();
        navigate(
          `/login?redirect=${encodeURIComponent(
            window.location.pathname + window.location.search
          )}`,
          { replace: true }
        );
      } finally {
        setIsAuthLoading(false);
      }
    };

    checkAuth();
  }, [navigate, setIsAuthLoading, setUser, clearUser]);

  useEffect(() => {
    const loadMyReviews = async () => {
      if (!user?.id) {
        setMyReviews([]);
        return;
      }

      try {
        setIsReviewLoading(true);

        // TODO:
        // 백엔드에 GET /api/v1/users/me/reviews 또는 동등한 API 추가 후 연결
        setMyReviews([]);
      } catch (error) {
        console.error("내 리뷰 목록 조회 실패:", error);
        setMyReviews([]);
      } finally {
        setIsReviewLoading(false);
      }
    };

    loadMyReviews();
  }, [user?.id]);

  const handleLogout = () => {
    clearUser();
    alert("로그아웃 되었습니다.");
    navigate("/login", { replace: true });
  };

  const handleNicknameEdit = () => {
    setIsEditingNickname(true);
  };

  const handleNicknameSave = () => {
    setIsEditingNickname(false);
  };

  const handleEditReview = (reviewId: number) => {
    const redirectPath =
      window.location.pathname + window.location.search;

    navigate(
      `/review/edit?reviewId=${reviewId}&redirect=${encodeURIComponent(
        redirectPath
      )}`
    );
  };

  const handleDeleteReview = async (reviewId: number) => {
    const confirmed = window.confirm("리뷰를 삭제하시겠습니까?");
    if (!confirmed) return;

    try {
      setDeletingReviewId(reviewId);

      await deleteReview(reviewId);

      setMyReviews((prev) =>
        prev.filter((review) => review.reviewId !== reviewId)
      );

      alert("리뷰가 삭제되었습니다.");
    } catch (error) {
      console.error("리뷰 삭제 실패:", error);
      alert("리뷰 삭제 중 오류가 발생했습니다.");
    } finally {
      setDeletingReviewId(null);
    }
  };

  if (isAuthLoading) {
    return (
      <div className="min-h-screen bg-transparent">
        <Header title="내 프로필" />
        <div className="max-w-4xl mx-auto px-4 py-20 flex items-center justify-center">
          <p className="text-primary">사용자 정보를 확인하는 중...</p>
        </div>
      </div>
    );
  }

  // 비로그인 사용자는 useEffect에서 이미 login으로 보냄
  if (!user) return null;

  return (
    <div className="min-h-screen bg-transparent">
      <Header title="내 프로필" />

      <div
        className="max-w-4xl mx-auto px-4 py-6"
        style={{ transform: "scale(1)" }}
      >
        <motion.div
          initial={{ y: -20, opacity: 0 }}
          animate={{ y: 0, opacity: 1 }}
          className="bg-primary/10 rounded-[40px_20px_45px_15px] p-8 border-2 border-primary/20 mb-6 text-primary"
        >
          <div className="flex items-center gap-6 mb-4">
            <motion.div
              whileHover={{ scale: 1.1, rotate: 5 }}
              className="w-20 h-20 bg-[#fdfaf7] border-2 border-primary/20 rounded-full flex items-center justify-center text-4xl cursor-pointer"
            >
              🥐
            </motion.div>

            <div className="flex-1">
              {isEditingNickname ? (
                <div className="flex items-center gap-2">
                  <input
                    type="text"
                    value={nickname}
                    onChange={(e) => setNickname(e.target.value)}
                    className="px-3 py-2 rounded-lg text-gray-800 outline-none"
                    autoFocus
                  />
                  <button
                    onClick={handleNicknameSave}
                    className="px-4 py-2 bg-primary text-white rounded-lg font-bold hover:bg-primary/90 transition-colors"
                  >
                    저장
                  </button>
                </div>
              ) : (
                <div className="flex items-center gap-3">
                  <h2 className="text-2xl font-bold">
                    {nickname || user?.nickname || user?.username || "사용자"}
                  </h2>
                  <button
                    onClick={handleNicknameEdit}
                    className="p-2 hover:bg-primary/20 rounded-full transition-colors font-bold text-primary"
                  >
                    ✎
                  </button>
                </div>
              )}
              <p className="text-amber-800 mt-1">🧭 빵집 탐험가</p>
              {user?.email && (
                <p className="text-sm text-primary/60 mt-1">{user.email}</p>
              )}
            </div>
          </div>

          <div className="flex justify-center gap-16 mt-6 pt-6 border-t border-primary/20">
            <div className="text-center">
              <div className="text-2xl font-bold">12</div>
              <div className="text-sm text-amber-800">저장한 빵집</div>
            </div>
            <div className="text-center">
              <div className="text-2xl font-bold">{myReviews.length}</div>
              <div className="text-sm text-amber-800">작성한 리뷰</div>
            </div>
          </div>
        </motion.div>

        <motion.div
          initial={{ y: 12, opacity: 0 }}
          animate={{ y: 0, opacity: 1 }}
          transition={{ delay: 0.12 }}
          className="bg-transparent rounded-[30px_15px_35px_10px] p-6 border-2 border-primary/20 mb-6"
        >
          <div className="flex items-center gap-2 mb-4">
            <span className="text-xl">📝</span>
            <h3 className="font-bold text-primary">내 리뷰</h3>
          </div>

          {isReviewLoading ? (
            <p className="text-sm text-primary/60">
              작성한 리뷰를 불러오는 중...
            </p>
          ) : myReviews.length > 0 ? (
            <div className="space-y-4">
              {myReviews.map((review) => (
                <div
                  key={review.reviewId}
                  className="p-4 bg-primary/5 rounded-[15px_25px_10px_20px] border border-primary/10"
                >
                  <div className="flex items-start justify-between gap-4 mb-2">
                    <div>
                      <h4 className="font-bold text-primary">
                        {review.bakeryName || `빵집 #${review.bakeryId ?? "-"}`}
                      </h4>
                      <p className="text-xs text-primary/50 mt-1">
                        {review.createdAt
                          ? new Date(review.createdAt).toLocaleDateString("ko-KR")
                          : ""}
                      </p>
                    </div>

                    <span className="text-sm font-bold text-primary">
                      ★ {review.rating}.0
                    </span>
                  </div>

                  <p className="text-sm text-primary/80 leading-relaxed mb-4 whitespace-pre-wrap">
                    {review.comment}
                  </p>

                  <div className="flex gap-2 justify-end">
                    <button
                      onClick={() => handleEditReview(review.reviewId)}
                      className="px-4 py-2 text-sm font-bold border border-primary/20 text-primary hover:bg-primary/5 rounded-md transition-colors"
                    >
                      수정
                    </button>

                    <button
                      onClick={() => handleDeleteReview(review.reviewId)}
                      disabled={deletingReviewId === review.reviewId}
                      className="px-4 py-2 text-sm font-bold border border-red-200 text-red-500 hover:bg-red-50 rounded-md transition-colors disabled:opacity-60"
                    >
                      {deletingReviewId === review.reviewId ? "삭제 중..." : "삭제"}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="p-4 bg-primary/5 rounded-[15px_25px_10px_20px] border border-primary/10">
              <p className="text-sm text-primary/60">
                아직 작성한 리뷰가 없습니다.
              </p>
            </div>
          )}
        </motion.div>

        <motion.div
          initial={{ y: 20, opacity: 0 }}
          animate={{ y: 0, opacity: 1 }}
          transition={{ delay: 0.2 }}
          className="bg-transparent rounded-[30px_15px_35px_10px] p-6 border-2 border-primary/20"
        >
          <div className="flex items-center gap-2 mb-4">
            <span className="text-xl">⚙️</span>
            <h3 className="font-bold text-primary">설정</h3>
          </div>

          <div className="space-y-4">
            <div className="flex items-center justify-between p-4 bg-primary/5 rounded-[15px_25px_10px_20px] border border-primary/10">
              <div className="flex items-center gap-3">
                <span className="text-xl">🔔</span>
                <div>
                  <h4 className="font-bold text-gray-800">알림 설정</h4>
                  <p className="text-sm text-gray-600">
                    새로운 추천을 받아보세요
                  </p>
                </div>
              </div>

              <motion.button
                whileTap={{ scale: 0.95 }}
                onClick={() => setNotifications(!notifications)}
                className={`w-14 h-8 rounded-full transition-colors ${
                  notifications ? "bg-primary/40" : "bg-primary/10"
                }`}
              >
                <motion.div
                  animate={{ x: notifications ? 24 : 0 }}
                  className="w-6 h-6 bg-white rounded-full mx-1"
                />
              </motion.button>
            </div>

            <motion.button
              whileHover={{ scale: 1.02 }}
              whileTap={{ scale: 0.98 }}
              onClick={handleLogout}
              className="w-full p-4 bg-transparent text-primary/60 rounded-xl font-bold hover:bg-primary/5 transition-colors border-2 border-primary/20"
            >
              로그아웃
            </motion.button>
          </div>
        </motion.div>
      </div>
    </div>
  );
}