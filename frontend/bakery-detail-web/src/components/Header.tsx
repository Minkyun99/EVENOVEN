"use client";

import Link from "next/link";
import { motion } from "motion/react";
import { useEffect, useState } from "react";

interface HeaderProps {
  reactAppUrl: string | undefined;
  reactSearchPath?: string;
}

export default function Header({
  reactAppUrl,
  reactSearchPath = "/search",
}: HeaderProps) {
  const [isMounted, setIsMounted] = useState(false);

  useEffect(() => {
    setIsMounted(true);
  }, []);

  const normalizedReactAppUrl = (reactAppUrl ?? "").replace(/\/$/, "");
  const buildReactUrl = (path: string) => `${normalizedReactAppUrl}${path}`;

  const handleBack = () => {
    if (typeof window === "undefined") return;

    const params = new URLSearchParams(window.location.search);
    const returnTo = params.get("returnTo");

    if (returnTo && returnTo.startsWith("/")) {
      window.location.href = buildReactUrl(returnTo);
      return;
    }

    window.location.href = buildReactUrl("/");
  };

  return (
    <header className="bg-white/95 backdrop-blur-sm border-b-2 border-primary/20 sticky top-0 z-50">
      <div className="max-w-4xl mx-auto flex items-center justify-between px-4 py-1">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={handleBack}
            className="ml-4 text-2xl font-bold text-primary transition-colors"
            aria-label="이전으로 돌아가기"
          >
            ←
          </button>
          <h1 className="text-xl font-bold text-primary">상세 정보</h1>
        </div>

        <Link href={buildReactUrl(reactSearchPath)}>
          <motion.div
            whileHover={{ scale: 1.1 }}
            whileTap={{ scale: 0.95 }}
            className={
              "p-2 rounded-full transition-colors flex items-center justify-center text-primary" +
              " hover:bg-primary/5"
            }
            title="빵집 검색"
          >
            <span className="text-4xl">⌕</span>
          </motion.div>
        </Link>
      </div>
    </header>
  );
}
