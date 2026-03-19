import type { Bakery } from "@/types/bakery";
import type { CurrentUser } from "@/types/auth";
import type { Review } from "@/types/review";
import Header from "@/components/Header";
import ReviewSection from "./ReviewSection";

type BakeryDetailReceiptProps = {
  bakery: Bakery;
  reviews: Review[];
  currentUser: CurrentUser | null;
};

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
                  {bakery.images?.length ? (
                    <img
                      src={bakery.images[0]}
                      alt={bakery.name}
                      className="w-full h-full object-cover"
                    />
                  ) : (
                    <div className="absolute inset-0 flex items-center justify-center">
                      <span className="text-gray-400 text-xs font-medium">
                        Kakao Map Loading...
                      </span>
                    </div>
                  )}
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
                      {bakery.address}
                    </span>
                  </div>

                  <div className="flex justify-between text-sm gap-6">
                    <span className="font-bold text-primary italic uppercase">
                      Phone
                    </span>
                    <span className="text-right text-primary font-medium">
                      {bakery.phone || "02-123-4567"}
                    </span>
                  </div>

                  <div className="flex justify-between text-sm gap-6">
                    <span className="font-bold text-primary italic uppercase">
                      Hours
                    </span>
                    <span className="text-right text-primary font-medium">
                      {bakery.hours || "09:00 - 21:00"}
                    </span>
                  </div>

                  <div className="flex justify-between text-sm gap-6">
                    <span className="font-bold text-primary italic uppercase">
                      Rating
                    </span>
                    <span className="text-right text-primary font-medium">
                      ★ {bakery.rating}
                    </span>
                  </div>

                  <div className="flex justify-between text-sm gap-6">
                    <span className="font-bold text-primary italic uppercase">
                      Specialty
                    </span>
                    <span className="text-right text-primary font-medium">
                      {bakery.keywords}
                    </span>
                  </div>
                </div>

                <div className="border-b border-dashed border-primary/30 my-4" />

                <div>
                  <h2 className="text-lg font-black text-primary mb-4 uppercase tracking-tighter">
                    Waiting Time
                  </h2>
                  <div className="grid grid-cols-2 gap-4">
                    {Object.entries(
                      bakery.waitingTime || { 평일: "15분", 주말: "40분" }
                    ).map(([day, time]) => (
                      <div
                        key={day}
                        className="flex flex-col border-l-2 border-primary/20 pl-4"
                      >
                        <span className="text-xs font-bold text-primary/60">
                          {day}
                        </span>
                        <span className="text-md mt-1 text-primary">{time}</span>
                      </div>
                    ))}
                  </div>
                </div>

                {bakery.description && (
                  <>
                    <div className="border-b border-dashed border-primary/30 my-4" />
                    <div className="border-t-2 border-primary pt-6">
                      <h2 className="text-lg font-black text-primary mb-4 uppercase tracking-tighter">
                        Bakery Story
                      </h2>
                      <p className="text-sm text-primary/80 leading-relaxed whitespace-pre-wrap">
                        {bakery.description}
                      </p>
                    </div>
                  </>
                )}

                {bakery.tags?.length ? (
                  <div className="border-t-2 border-primary pt-6">
                    <h2 className="text-lg font-black text-primary mb-4 uppercase tracking-tighter">
                      Tags
                    </h2>
                    <div className="flex flex-wrap gap-2">
                      {bakery.tags.map((tag) => (
                        <span
                          key={tag}
                          className="px-3 py-1 text-xs border border-primary/10 rounded-full text-primary"
                        >
                          #{tag}
                        </span>
                      ))}
                    </div>
                  </div>
                ) : null}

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