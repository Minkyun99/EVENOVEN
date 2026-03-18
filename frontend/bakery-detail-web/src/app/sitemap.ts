import type { MetadataRoute } from "next";

type BakeryItem = {
  id: string;
  slug: string;
};

async function getBakeryList(): Promise<BakeryItem[]> {
  const useMock = process.env.NEXT_PUBLIC_USE_MOCK === "true";
  const siteUrl = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";
  const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL;

  if (useMock) {
    return [
      {
        id: "550e8400-e29b-41d4-a716-446655440000",
        slug: "성심당-본점",
      },
    ];
  }

  if (!apiBaseUrl) {
    return [];
  }

  const res = await fetch(
    `${apiBaseUrl}/api/v1/bakeries?page=1&size=1000`,
    { next: { revalidate: 3600 } }
  );

  if (!res.ok) return [];

  const json = await res.json();
  const data = Array.isArray(json) ? json : json.data ?? json.content ?? [];

  return data;
}

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const siteUrl = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";
  const bakeries = await getBakeryList();

  return bakeries.map((bakery) => ({
    url: `${siteUrl}/bakeries/${bakery.slug}/${bakery.id}`,
    lastModified: new Date(),
    changeFrequency: "weekly",
    priority: 0.8,
  }));
}