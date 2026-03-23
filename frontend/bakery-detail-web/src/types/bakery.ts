export type BakeryBusinessHours = {
  monday?: string;
  tuesday?: string;
  wednesday?: string;
  thursday?: string;
  friday?: string;
  saturday?: string;
  sunday?: string;
};

export type BakeryKeywordDetails =
  | Record<string, unknown>
  | unknown[]
  | null
  | undefined;

export type BakeryDetail = {
  id: string;
  name: string;
  category?: string;
  district?: string;
  roadAddress?: string;
  jibunAddress?: string;
  phone?: string;
  url?: string;
  slug: string;
  latitude?: number;
  longitude?: number;
  businessHours?: BakeryBusinessHours;
  waitingPrediction?: number;
  rating?: number;
  keywordDetails?: BakeryKeywordDetails;
  createdAt?: string;
  updatedAt?: string;
};

export type BakeryDetailApiResponse = {
  success: boolean;
  code?: string;
  message: string;
  data: BakeryDetail;
};

export type KakaoMapProps = {
  bakeries: BakeryDetail[];
  className?: string;
  onMarkerClick?: (bakery: BakeryDetail) => void;
  showRoute?: boolean;
};