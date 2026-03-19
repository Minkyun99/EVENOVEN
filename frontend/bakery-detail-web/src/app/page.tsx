import Link from "next/link";

const testSlug = "seongsimdang-bonjeom";
const testId = "550e8400-e29b-41d4-a716-446655440000";

export default function Home() {
  return (
    <main className="min-h-screen bg-[#f3efe8] px-6 py-12">
      <div className="mx-auto max-w-3xl">
        <p className="text-[10px] font-bold tracking-[0.4em] text-primary/50 mb-3 uppercase">
          *** EvenOven Bakery Detail ***
        </p>

        <h1 className="text-4xl font-black text-primary mb-4">
          SEO용 빵집 상세 페이지 테스트
        </h1>

        <p className="text-primary/70 mb-8">
          아래 링크를 눌러 빵집 상세 페이지를 확인할 수 있습니다.
        </p>

        <Link
          href={`/bakeries/${testSlug}/${testId}`}
          className="inline-flex items-center justify-center border border-primary px-5 py-3 text-sm font-bold text-primary hover:bg-primary/5"
        >
          상세 페이지 보기
        </Link>
      </div>
    </main>
  );
}