import type { MouseEvent } from "react";

interface PaginationProps {
  currentPage: number;
  totalPages: number;
  onPageChange: (page: number) => void;
  hasNext?: boolean;
  groupSize?: number;
  className?: string;
}

export default function Pagination({
  currentPage,
  totalPages,
  onPageChange,
  hasNext,
  groupSize = 5,
  className = "",
}: PaginationProps) {
  if (totalPages <= 1) {
    return null;
  }

  const normalizedGroup = Math.max(1, Math.round(groupSize));
  const start =
    Math.floor((currentPage - 1) / normalizedGroup) * normalizedGroup + 1;
  const end = Math.min(start + normalizedGroup - 1, totalPages);
  const numbers = Array.from({ length: end - start + 1 }, (_, i) => start + i);

  const goToPage = (page: number) => {
    if (page < 1 || page > totalPages || page === currentPage) {
      return;
    }
    onPageChange(page);
  };

  const previousDisabled = currentPage === 1;
  const nextDisabled =
    currentPage >= totalPages || (hasNext === false && currentPage >= totalPages);

  const handleClick =
    (page: number) => (event: MouseEvent<HTMLButtonElement>) => {
      event.preventDefault();
      goToPage(page);
    };

  return (
    <div
      className={`flex items-center justify-center gap-2 py-8 ${className}`.trim()}
    >
      <button
        type="button"
        onClick={handleClick(currentPage - 1)}
        disabled={previousDisabled}
        className="w-8 h-8 rounded-lg border-2 border-primary/20 text-primary/40 hover:border-primary/80 hover:text-primary/80 disabled:opacity-20 transition-all text-sm font-bold"
      >
        ‹
      </button>

      {numbers.map((page) => (
        <button
          key={page}
          type="button"
          onClick={handleClick(page)}
          className={`w-8 h-8 rounded-lg border-2 text-sm font-bold transition-all ${
            currentPage === page
              ? "border-primary/80 bg-primary/80 text-white"
              : "border-primary/40 text-primary/40 hover:border-primary/80 hover:text-primary/80"
          }`}
        >
          {page}
        </button>
      ))}

      <button
        type="button"
        onClick={handleClick(currentPage + 1)}
        disabled={nextDisabled}
        className="w-8 h-8 rounded-lg border-2 border-primary/20 text-primary/40 hover:border-primary/80 hover:text-primary disabled:opacity-20 transition-all text-sm font-bold"
      >
        ›
      </button>
    </div>
  );
}