import { useNavigate } from "react-router";
// Lucide icons removed
import { motion } from "motion/react";
import { useState } from "react";
import Header from "../components/Header";
import { getBakeryEmoji } from "../../utils/bakeries";

export default function SharePage() {
  const navigate = useNavigate();
  const [copied, setCopied] = useState(false);
  const shareUrl = "https://bakery-finder.app/share/my-favorites";

  const handleCopyLink = () => {
    navigator.clipboard.writeText(shareUrl);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const shareOptions = [
    {
      name: "카카오톡",
      icon: "💬",
      color: "bg-yellow-400",
      action: () => console.log("Share to KakaoTalk"),
    },
    {
      name: "페이스북",
      icon: "📘",
      color: "bg-[#1877F2]",
      action: () => console.log("Share to Facebook"),
    },
    {
      name: "트위터",
      icon: "🐦",
      color: "bg-[#1DA1F2]",
      action: () => console.log("Share to Twitter"),
    },
    {
      name: "메시지",
      icon: "✉️",
      color: "bg-[#34D399]",
      action: () => console.log("Share via Message"),
    },
  ];

  return (
    <div className="min-h-screen bg-transparent">
      {/* 헤더 */}
      <Header title="공유하기" onBack={() => navigate(-1)} />

      <div className="max-w-4xl mx-auto px-4 py-6">
        {/* 공유할 콘텐츠 미리보기 */}
        <motion.div
          initial={{ y: -20, opacity: 0 }}
          animate={{ y: 0, opacity: 1 }}
          className="bg-transparent rounded-[40px_20px_45px_15px] p-6 border-2 border-primary/20 mb-8"
        >
          <div className="text-center mb-6">
            <div className="text-6xl mb-4">🥐</div>
            <h2 className="font-bold text-gray-800 text-xl mb-2">
              따뜻한 크로와상님의 빵집 추천
            </h2>
            <p className="text-gray-600">
              내가 좋아하는 빵집들을 친구들과 공유해보세요!
            </p>
          </div>

          <div className="bg-primary/5 rounded-[15px_25px_10px_20px] p-6 border border-primary/10">
            <div className="space-y-2">
              <div className="flex items-center gap-2 text-sm">
                <span className="text-lg">{getBakeryEmoji("바게트")}</span>
                <span className="text-gray-800">달콤한 아침 베이커리</span>
              </div>
              <div className="flex items-center gap-2 text-sm">
                <span className="text-lg">{getBakeryEmoji("식빵")}</span>
                <span className="text-gray-800">빵빵터지는집</span>
              </div>
              <div className="flex items-center gap-2 text-sm">
                <span className="text-lg">{getBakeryEmoji("크로와상")}</span>
                <span className="text-gray-800 font-medium">따끈따끈 베이커리</span>
              </div>
            </div>
          </div>
        </motion.div>

        {/* 링크 복사 */}
        <motion.div
          initial={{ y: 20, opacity: 0 }}
          animate={{ y: 0, opacity: 1 }}
          transition={{ delay: 0.1 }}
          className="bg-transparent rounded-[30px_15px_35px_10px] p-6 border-2 border-primary/20 mb-6"
        >
          <h3 className="font-bold text-primary mb-4 flex items-center gap-2">
            <span className="text-xl">📋</span>
            링크 복사
          </h3>

          <div className="flex items-center gap-2">
            <input
              type="text"
              value={shareUrl}
              readOnly
              className="flex-1 px-4 py-3 bg-transparent border-2 border-primary/10 rounded-xl outline-none"
            />
            <motion.button
              whileHover={{ scale: 1.05 }}
              whileTap={{ scale: 0.95 }}
              onClick={handleCopyLink}
              className={`px-6 py-3 rounded-xl font-bold transition-all border-2 ${copied
                ? "bg-primary border-primary text-white"
                : "bg-transparent border-primary text-primary hover:bg-primary/5"
                }`}
            >
              {copied ? "복사됨! ✓" : "복사"}
            </motion.button>
          </div>
        </motion.div>

        {/* SNS 공유 */}
        <motion.div
          initial={{ y: 20, opacity: 0 }}
          animate={{ y: 0, opacity: 1 }}
          transition={{ delay: 0.2 }}
          className="bg-transparent rounded-[15px_35px_10px_30px] p-6 border-2 border-primary/20 shadow-none mb-4"
        >
          <h3 className="font-bold text-primary mb-4">SNS로 공유하기</h3>

          <div className="grid grid-cols-2 gap-4">
            {shareOptions.map((option, index) => (
              <motion.button
                key={option.name}
                className={`${option.color} rounded-[30px_15px_35px_10px] border-4 border-[#00000010] p-6 transition-all`}
              >
                <div className="flex flex-col items-center gap-3">
                  {typeof option.icon === "string" ? (
                    <div className="text-5xl">{option.icon}</div>
                  ) : (
                    option.icon
                  )}
                  <span className="text-white font-bold">{option.name}</span>
                </div>
              </motion.button>
            ))}
          </div>
        </motion.div>

        {/* 안내 메시지 */}
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: 0.6 }}
          className="mt-6 p-4 bg-primary/10 border border-primary/20 rounded-xl"
        >
          <p className="text-sm text-primary text-center font-medium">
            💡 친구들과 맛있는 빵집을 공유하고 함께 즐겨보세요!
          </p>
        </motion.div>
      </div>
    </div>
  );
}