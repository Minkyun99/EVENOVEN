import type { Review } from "./Review";

export interface BakeryBusinessHours {
  monday?: string;
  tuesday?: string;
  wednesday?: string;
  thursday?: string;
  friday?: string;
  saturday?: string;
  sunday?: string;
}

export type BakeryKeywordDetails = Record<string, string>;

export interface Bakery {
  id: string;
  name: string;
  slug: string;
  category?: string;
  district?: string;
  roadAddress?: string;
  jibunAddress?: string;
  phone?: string;
  url?: string;
  latitude?: number;
  longitude?: number;
  businessHours?: BakeryBusinessHours;
  waitingPrediction?: number;
  rating?: number;
  keywordDetails?: BakeryKeywordDetails;
  createdAt?: string;
  updatedAt?: string;
}

export interface BakeryDetail extends Bakery {
  reviews?: Review[];
}

export interface ApiResponse<T> {
  success: boolean;
  code?: string;
  message: string;
  data: T;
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
  showRoute?: boolean;
  hideControls?: boolean;
}