import type { Review } from "./Review";

export interface Bakery {
  id: number | string;
  name: string;
  slug: string;
  road_address: string;
  jibun_address?: string;
  category?: string;
  district?: string;
  specialty?: string;
  rating: number;
  phone?: string;
  url?: string;
  monday?: string;
  tuesday?: string;
  wednesday?: string;
  thursday?: string;
  friday?: string;
  saturday?: string;
  sunday?: string;
  tags?: string[];
  latitude: number | string;
  longitude: number | string;
  waiting_prediction?: {
    predictions: {
      [key: string]: {
        predicted_wait_minutes: number;
      };
    };
    peak_times?: {
      busiest_days: Array<{ day: string; avg_wait: number }>;
      quietest_days: Array<{ day: string; avg_wait: number }>;
    };
    recommendations?: Array<{
      type: string;
      message: string;
      day?: string;
      priority: number;
    }>;
  };
  keyword_details?: {
    menu_labels?: string[];
    topping_labels?: string[];
    taste_labels?: string[];
    texture_labels?: string[];
    store_labels?: string[];
    final_keywords: string[];
    keyword_stats?: {
      [key: string]: {
        pos_count: number;
        ratio: number;
      };
    };
  };
}

export interface BakeryDetail extends Bakery {
  description?: string;
  hours?: string;
  phone?: string;
  waitingTime?: Record<string, string>;
  images?: string[];
  reviews?: Review[];
}

export interface BakeryDetailModalProps {
  isOpen: boolean;
  onClose: () => void;
  bakery: BakeryDetail | null;
}

export interface KakaoMapProps {
  bakeries: Bakery[];
  className?: string;
  onMarkerClick?: (bakery: Bakery) => void;
}