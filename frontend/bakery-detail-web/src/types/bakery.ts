export type Bakery = {
  id: string;
  name: string;
  slug: string;
  address: string;
  rating: number;
  keywords: string;
  hours?: string;
  phone?: string;
  waitingTime?: Record<string, string>;
  tags?: string[];
  description?: string;
  images?: string[];
  latitude?: number;
  longitude?: number;
};