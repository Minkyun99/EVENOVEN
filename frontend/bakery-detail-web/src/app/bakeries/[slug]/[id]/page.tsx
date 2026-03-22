import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getCurrentUser } from "@/lib/auth/getCurrentUser";
import { getBakery } from "@/lib/api/bakery";
import { getBakeryReviews } from "@/lib/api/reviews.server";
import BakeryDetailReceipt from "@/components/bakery/BakeryDetailReceipt";

type Props = {
  params: Promise<{ slug: string; id: string }>;
};

export const revalidate = 3600;

export async function generateMetadata({
  params,
}: Props): Promise<Metadata> {
  const { id } = await params;
  const bakery = await getBakery(id);

  if (!bakery) {
    return {
      title: "빵집을 찾을 수 없습니다",
      description: "요청한 빵집 정보를 찾을 수 없습니다.",
    };
  }

  const siteUrl = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";
  const canonical = `${siteUrl}/bakeries/${bakery.slug}/${bakery.id}`;

  const address =
    bakery.roadAddress || bakery.jibunAddress || "주소 정보 없음";

  const keywordText = bakery.keywordDetails
    ? Object.keys(bakery.keywordDetails).join(", ")
    : "";

  const description =
    `${bakery.name}의 위치, 운영시간, 대표 메뉴와 리뷰를 확인해보세요.` +
    (address ? ` 주소: ${address}.` : "") +
    (keywordText ? ` 대표 키워드: ${keywordText}.` : "");

  return {
    title: `${bakery.name} | EvenOven`,
    description,
    alternates: {
      canonical,
    },
    openGraph: {
      title: `${bakery.name} | EvenOven`,
      description,
      url: canonical,
    },
  };
}

export default async function BakeryPage({ params }: Props) {
  const { id } = await params;

  const [bakery, currentUser, reviews] = await Promise.all([
    getBakery(id),
    getCurrentUser(),
    getBakeryReviews(id),
  ]);

  if (!bakery) notFound();

  const address =
    bakery.roadAddress || bakery.jibunAddress || "주소 정보 없음";

  return (
    <>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: JSON.stringify({
            "@context": "https://schema.org",
            "@type": "Bakery",
            name: bakery.name,
            address,
            telephone: bakery.phone,
            url: bakery.url,
            geo:
              typeof bakery.latitude === "number" &&
              typeof bakery.longitude === "number"
                ? {
                    "@type": "GeoCoordinates",
                    latitude: bakery.latitude,
                    longitude: bakery.longitude,
                  }
                : undefined,
          }),
        }}
      />

      <BakeryDetailReceipt
        bakery={bakery}
        reviews={reviews}
        currentUser={currentUser}
      />
    </>
  );
}