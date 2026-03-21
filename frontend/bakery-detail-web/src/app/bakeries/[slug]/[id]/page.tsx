import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getCurrentUser } from "@/lib/auth/getCurrentUser";
import { getBakery } from "@/lib/api/bakery";
import { getBakeryReviews } from "@/lib/api/reviews.server";
import BakeryDetailReceipt from "@/components/bakery/BakeryDetailReceipt";
import type { BakeryDetail } from "@/types/bakery";

type Props = {
  params: Promise<{ slug: string; id: string }>;
};

export const revalidate = 3600;

function isUuid(value: string) {
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(
    value
  );
}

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

function buildMetadataDescription(bakery: BakeryDetail) {
  const address =
    bakery.roadAddress || bakery.jibunAddress || "주소 정보 없음";

  const keywordEntries = normalizeKeywordEntries(bakery.keywordDetails);
  const keywordText = keywordEntries.map((item) => item.label).join(", ");

  return (
    `${bakery.name}의 위치, 운영시간, 대표 메뉴와 리뷰를 확인해보세요.` +
    (address ? ` 주소: ${address}.` : "") +
    (keywordText ? ` 대표 키워드: ${keywordText}.` : "")
  );
}

type SchemaAddress = {
  "@type": "PostalAddress";
  streetAddress?: string;
  addressLocality?: string;
  addressCountry: string;
};

type SchemaGeo = {
  "@type": "GeoCoordinates";
  latitude: number;
  longitude: number;
};

export async function generateMetadata({
  params,
}: Props): Promise<Metadata> {
  const { id } = await params;

  if (!isUuid(id)) {
    return {
      title: "빵집을 찾을 수 없습니다",
      description: "요청한 빵집 정보를 찾을 수 없습니다.",
    };
  }

  const bakery = await getBakery(id);

  if (!bakery) {
    return {
      title: "빵집을 찾을 수 없습니다",
      description: "요청한 빵집 정보를 찾을 수 없습니다.",
    };
  }

  const siteUrl = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";
  const canonical = `${siteUrl}/bakeries/${bakery.slug}/${bakery.id}`;
  const description = buildMetadataDescription(bakery);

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

  if (!isUuid(id)) {
    notFound();
  }

  const [bakery, currentUser, reviews] = await Promise.all([
    getBakery(id),
    getCurrentUser(),
    getBakeryReviews(id),
  ]);

  if (!bakery) notFound();

  const schemaAddress: SchemaAddress | undefined =
    bakery.roadAddress || bakery.jibunAddress || bakery.district
      ? {
          "@type": "PostalAddress",
          streetAddress: bakery.roadAddress || bakery.jibunAddress,
          addressLocality: bakery.district,
          addressCountry: "KR",
        }
      : undefined;

  const schemaGeo: SchemaGeo | undefined =
    typeof bakery.latitude === "number" &&
    typeof bakery.longitude === "number"
      ? {
          "@type": "GeoCoordinates",
          latitude: bakery.latitude,
          longitude: bakery.longitude,
        }
      : undefined;

  const schemaData = {
    "@context": "https://schema.org",
    "@type": "Bakery",
    name: bakery.name,
    telephone: bakery.phone,
    url: bakery.url,
    address: schemaAddress,
    geo: schemaGeo,
  };

  return (
    <>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: JSON.stringify(schemaData),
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