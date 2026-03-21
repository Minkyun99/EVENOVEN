import type { BakeryDetail } from "@/types/bakery";
import type { CurrentUser } from "@/types/auth";
import type { ReviewSummary } from "@/types/review";
import Header from "@/components/Header";
import ReviewSection from "./ReviewSection";

type BakeryDetailReceiptProps = {
  bakery: BakeryDetail;
  reviews: ReviewSummary[];
  currentUser: CurrentUser | null;
};

const DAY_LABELS: Array<{
  key: keyof NonNullable<BakeryDetail["businessHours"]>;
  label: string;
}> = [
  { key: "monday", label: "월" },
  { key: "tuesday", label: "화" },
  { key: "wednesday", label: "수" },
  { key: "thursday", label: "목" },
  { key: "friday", label: "금" },
  { key: "saturday", label: "토" },
  { key: "sunday", label: "일" },
];

function stringifyKeywordValue(value: unknown): string {
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }

  if (Array.isArray(value)) {
    return value
      .map((item) => stringifyKeywordValue(item))
      .filter(Boolean)
      .join(", ");
  }

  if (value && typeof value === "object") {
    const obj = value as Record<string, unknown>;

    const preferredKeys = [
      "label",
      "name",
      "keyword",
      "description",
      "summary",
      "text",
      "value",
      "topKeyword",
      "representativeKeyword",
    ];

    for (const key of preferredKeys) {
      const candidate = obj[key];
      if (
        typeof candidate === "string" ||
        typeof candidate === "number" ||
        typeof candidate === "boolean"
      ) {
        return String(candidate);
      }
    }

    return Object.entries(obj)
      .map(([k, v]) => {
        if (
          typeof v === "string" ||
          typeof v === "number" ||
          typeof v === "boolean"
        ) {
          return `${k}: ${String(v)}`;
        }

        if (Array.isArray(v)) {
          const joined = v
            .map((item) => stringifyKeywordValue(item))
            .filter(Boolean)
            .join(", ");
          return joined ? `${k}: ${joined}` : "";
        }

        return "";
      })
      .filter(Boolean)
      .join(", ");
  }

  return "";
}

function normalizeKeywordEntries(
  raw: unknown
): Array<{ label: string; value: string }> {
  if (!raw) return [];

  if (Array.isArray(raw)) {
    return raw
      .map((item, index) => ({
        label: `키워드 ${index + 1}`,
        value: stringifyKeywordValue(item),
      }))
      .filter((item) => item.value);
  }

  if (typeof raw !== "object") return [];

  return Object.entries(raw as Record<string, unknown>)
    .map(([label, value]) => ({
      label,
      value: stringifyKeywordValue(value),
    }))
    .filter((item) => item.label && item.value);
}

export default function BakeryDetailReceipt({
  bakery,
  reviews,
  currentUser,
}: BakeryDetailReceiptProps) {
  const reactAppUrl =
    process.env.NEXT_PUBLIC_REACT_APP_URL || "http://localhost:5173";

  const siteUrl =
    process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";

  const detailRedirectUrl = `${siteUrl}/bakeries/${bakery.slug}/${bakery.id}`;

  const reviewWriteUrl =
    `${reactAppUrl}/review/write` +
    `?bakeryId=${encodeURIComponent(String(bakery.id))}` +
    `&bakeryName=${encodeURIComponent(bakery.name)}` +
    `&redirect=${encodeURIComponent(detailRedirectUrl)}`;

  const address =
    bakery.roadAddress || bakery.jibunAddress || "주소 정보 없음";

  const keywordEntries = normalizeKeywordEntries(bakery.keywordDetails);

  const keywordText =
    keywordEntries.length > 0
      ? keywordEntries
          .map(({ label, value }) => `${label} · ${value}`)
          .join(", ")
      : "대표 메뉴 정보 없음";

  const waitingText =
    typeof bakery.waitingPrediction === "number"
      ? `예상 ${bakery.waitingPrediction}분`
      : "대기 정보 없음";

  const businessHours = bakery.businessHours ?? {};

  return (
    <>
      <Header reactAppUrl={reactAppUrl} />

      <main className="min-h-screen bg-[#f3efe8] px-4 py-8 sm:px-6 sm:py-10">
        <div className="mx-auto w-full max-w-3xl">
          <div
            className="relative w-full max-h-none bg-[#f9f9f9] shadow-2xl flex flex-col text-[#333] overflow-hidden"
            style={{ filter: "drop-shadow(0 20px 25px rgba(0,0,0,0.2))" }}
          >
            <div className="flex-1 overflow-y-auto px-6 py-10 sm:px-10 scrollbar-hide">
              <div className="text-center mb-8">
                <p className="text-[10px] font-bold tracking-[0.4em] text-primary/50 mb-3 uppercase">
                  *** Bakery Receipt ***
                </p>
                <h1 className="text-3xl font-black text-primary mb-6 tracking-tight">
                  {bakery.name}
                </h1>

                <div className="relative w-full h-44 bg-gray-100 rounded-sm overflow-hidden border border-gray-200 mb-2">
                  <div className="absolute inset-0 flex items-center justify-center">
                    <span className="text-gray-400 text-xs font-medium">
                      Kakao Map Loading...
                    </span>
                  </div>
                </div>
              </div>

              <div className="space-y-6">
                <div className="space-y-3 border-t-2 border-primary pt-6">
                  <div className="flex justify-between text-lg font-black text-primary mb-4">
                    <span>INFO</span>
                    <span>DETAILS</span>
                  </div>

                  <div className="flex justify-between text-sm leading-snug gap-6">
                    <span className="font-bold text-primary shrink-0 mr-8 italic uppercase">
                      Address
                    </span>
                    <span className="text-right text-primary font-medium">
                      {address}
                    </span>
                  </div>

                  <div className="flex justify-between text-sm gap-6">
                    <span className="font-bold text-primary italic uppercase">
                      Category
                    </span>
                    <span className="text-right text-primary font-medium">
                      {bakery.category || "정보 없음"}
                    </span>
                  </div>

                  <div className="flex justify-between text-sm gap-6">
                    <span className="font-bold text-primary italic uppercase">
                      District
                    </span>
                    <span className="text-right text-primary font-medium">
                      {bakery.district || "정보 없음"}
                    </span>
                  </div>

                  <div className="flex justify-between text-sm gap-6">
                    <span className="font-bold text-primary italic uppercase">
                      Phone
                    </span>
                    <span className="text-right text-primary font-medium">
                      {bakery.phone || "전화번호 정보 없음"}
                    </span>
                  </div>

                  <div className="flex justify-between text-sm gap-6">
                    <span className="font-bold text-primary italic uppercase">
                      Rating
                    </span>
                    <span className="text-right text-primary font-medium">
                      {typeof bakery.rating === "number"
                        ? `★ ${bakery.rating}`
                        : "평점 정보 없음"}
                    </span>
                  </div>

                  <div className="flex justify-between text-sm gap-6">
                    <span className="font-bold text-primary italic uppercase">
                      Specialty
                    </span>
                    <span className="text-right text-primary font-medium">
                      {keywordText}
                    </span>
                  </div>
                </div>

                <div className="border-b border-dashed border-primary/30 my-4" />

                <div>
                  <h2 className="text-lg font-black text-primary mb-4 uppercase tracking-tighter">
                    Waiting Time
                  </h2>
                  <div className="border-l-2 border-primary/20 pl-4">
                    <span className="text-md text-primary">{waitingText}</span>
                  </div>
                </div>

                <div className="border-b border-dashed border-primary/30 my-4" />

                <div className="border-t-2 border-primary pt-6">
                  <h2 className="text-lg font-black text-primary mb-4 uppercase tracking-tighter">
                    Business Hours
                  </h2>

                  <div className="grid grid-cols-2 gap-4">
                    {DAY_LABELS.map(({ key, label }) => (
                      <div
                        key={key}
                        className="flex flex-col border-l-2 border-primary/20 pl-4"
                      >
                        <span className="text-xs font-bold text-primary/60">
                          {label}
                        </span>
                        <span className="text-md mt-1 text-primary">
                          {businessHours[key] || "정보 없음"}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>

                {keywordEntries.length > 0 && (
                  <div className="border-t-2 border-primary pt-6">
                    <h2 className="text-lg font-black text-primary mb-4 uppercase tracking-tighter">
                      Signature Keywords
                    </h2>
                    <div className="flex flex-wrap gap-2">
                      {keywordEntries.map(({ label, value }, index) => (
                        <span
                          key={`${label}-${index}`}
                          className="px-3 py-1 text-xs border border-primary/10 rounded-full text-primary"
                        >
                          #{label} {value}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                <div className="border-t-2 border-primary pt-6">
                  <div className="flex items-center justify-between gap-4 mb-4">
                    <h2 className="text-lg font-black text-primary uppercase tracking-tighter">
                      Customer Reviews
                    </h2>

                    <a
                      href={reviewWriteUrl}
                      className="shrink-0 px-4 py-2 border-2 border-primary text-primary text-sm font-bold rounded-none hover:bg-primary/5 transition-colors"
                    >
                      리뷰 작성하기
                    </a>
                  </div>

                  <ReviewSection
                    initialReviews={reviews}
                    currentUser={currentUser}
                    redirectUrl={detailRedirectUrl}
                  />
                </div>
              </div>
            </div>
          </div>
        </div>
      </main>
    </>
  );
}