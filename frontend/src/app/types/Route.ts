export interface RouteBakery {
  id: string;
  name: string;
  slug: string;
  roadAddress: string;
  rating: number;
  latitude: number;
  longitude: number;
  category?: string;
  district?: string;
  jibunAddress?: string;
  keywordDetails?: Record<string, string>;
}

export interface RouteItem {
  id: number | string;
  title: string;
  description: string;
  date: string;
  isPublic: boolean;
  bakeries: RouteBakery[];
  ownerNickname?: string;
  ownerUserId?: number;
}

export interface SaveRouteRequest {
  title: string;
  description: string;
  bakeries: RouteBakery[];
}

export interface SaveRouteResponse {
  success: boolean;
  message?: string;
  data?: RouteItem;
}
