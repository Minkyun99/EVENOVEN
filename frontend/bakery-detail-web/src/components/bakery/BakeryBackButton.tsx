"use client";

interface BakeryBackButtonProps {
  reactAppUrl: string;
  label?: string;
}

export default function BakeryBackButton({
  reactAppUrl,
  label = "이전 페이지로",
}: BakeryBackButtonProps) {
  const normalizedReactAppUrl = reactAppUrl.replace(/\/$/, "");

  const buildReactUrl = (path: string) => {
    if (!path.startsWith("/")) {
      return `${normalizedReactAppUrl}/`;
    }

    return `${normalizedReactAppUrl}${path}`;
  };

  const getSafeReturnTo = () => {
    const params = new URLSearchParams(window.location.search);
    const returnTo = params.get("returnTo");

    if (!returnTo) return null;
    if (!returnTo.startsWith("/")) return null;

    return returnTo;
  };

  const handleBack = () => {
    const safeReturnTo = getSafeReturnTo();

    if (window.history.length > 1) {
      window.history.back();
      return;
    }

    if (safeReturnTo) {
      window.location.href = buildReactUrl(safeReturnTo);
      return;
    }

    window.location.href = buildReactUrl("/");
  };

  return (
    <button
      type="button"
      onClick={handleBack}
      className="inline-flex items-center gap-2 text-sm font-medium text-primary/70 hover:text-primary transition-colors"
      aria-label="이전 페이지로 이동"
    >
      <span className="text-base">←</span>
      <span>{label}</span>
    </button>
  );
}