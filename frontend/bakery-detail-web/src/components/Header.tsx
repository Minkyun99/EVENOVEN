"use client";

interface HeaderProps {
  reactAppUrl: string;
  reactSearchPath?: string;
}

export default function Header({
  reactAppUrl,
  reactSearchPath = "/search",
}: HeaderProps) {
  const normalizedReactAppUrl = reactAppUrl.replace(/\/$/, "");

  const buildReactUrl = (path: string) => {
    return `${normalizedReactAppUrl}${path}`;
  };

  const getReturnTo = () => {
    const params = new URLSearchParams(window.location.search);
    const returnTo = params.get("returnTo");

    if (!returnTo) return null;
    if (!returnTo.startsWith("/")) return null;

    return returnTo;
  };

  const handleBack = () => {
    const returnTo = getReturnTo();

    /**
     * ✅ 1순위: 무조건 React 이전 페이지
     */
    if (returnTo) {
      window.location.href = buildReactUrl(returnTo);
      return;
    }

    /**
     * ❗ fallback (이건 거의 안 타야 정상)
     */
    window.location.href = buildReactUrl("/");
  };

  return (
    <header className="flex flex-col bg-white/95 backdrop-blur-sm border-b-2 border-primary/20 sticky top-0 z-50">
      <div className="max-w-7xl my-1 mx-4 flex items-center justify-between">

        {/* 뒤로가기 */}
        <button
          onClick={handleBack}
          className="p-3 text-2xl font-bold text-primary"
        >
          ←
        </button>

        {/* 검색 */}
        <a href={buildReactUrl(reactSearchPath)}>
          <span className="text-3xl text-primary">⌕</span>
        </a>
      </div>
    </header>
  );
}