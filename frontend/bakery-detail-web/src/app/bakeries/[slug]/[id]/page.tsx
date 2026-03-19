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

  return {
    title: `${bakery.name} | EvenOven`,
    description:
      bakery.description ||
      `${bakery.name}의 위치, 운영시간, 대표 메뉴와 리뷰를 확인해보세요.`,
    alternates: {
      canonical,
    },
    openGraph: {
      title: `${bakery.name} | EvenOven`,
      description:
        bakery.description ||
        `${bakery.name}의 위치, 운영시간, 대표 메뉴와 리뷰를 확인해보세요.`,
      url: canonical,
      images: bakery.images?.length ? [bakery.images[0]] : [],
    },
  };
}

export default async function BakeryPage({ params }: Props) {
  const { id, slug } = await params;

  const [bakery, currentUser, reviews] = await Promise.all([
    getBakery(id),
    getCurrentUser(),
    getBakeryReviews(id),
  ]);

  if (!bakery) notFound();

  const siteUrl = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";
  const reactAppUrl =
    process.env.NEXT_PUBLIC_REACT_APP_URL || "http://localhost:5173";

  const currentDetailUrl = `${siteUrl}/bakeries/${slug}/${id}`;

  const reviewWriteUrl =
    `${reactAppUrl}/review/write` +
    `?bakeryId=${encodeURIComponent(String(bakery.id))}` +
    `&bakeryName=${encodeURIComponent(bakery.name)}` +
    `&redirect=${encodeURIComponent(currentDetailUrl)}`;

  return (
    <>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: JSON.stringify({
            "@context": "https://schema.org",
            "@type": "Bakery",
            name: bakery.name,
            address: bakery.address,
            telephone: bakery.phone,
            image: bakery.images?.[0],
            description: bakery.description,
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