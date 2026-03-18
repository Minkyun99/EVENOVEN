import { useEffect } from "react";

interface UseSectionScrollParams {
  containerRef: React.RefObject<HTMLDivElement | null>;
  onSectionChange: (section: number) => void;
}

export const useSectionScroll = ({
  containerRef,
  onSectionChange,
}: UseSectionScrollParams) => {
  useEffect(() => {
    const handleScroll = () => {
      if (!containerRef.current) return;

      const scrollTop = containerRef.current.scrollTop;
      const sectionHeight = window.innerHeight;
      onSectionChange(Math.round(scrollTop / sectionHeight));
    };

    const container = containerRef.current;
    container?.addEventListener("scroll", handleScroll);

    return () => container?.removeEventListener("scroll", handleScroll);
  }, [containerRef, onSectionChange]);
};
