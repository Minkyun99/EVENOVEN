export interface RouteBakery {
  id: number | string;
  name: string;
  slug: string;
  road_address: string;
  rating: number;
  latitude: number | string;
  longitude: number | string;
  address?: string;
  specialty?: string;
  category?: string;
  district?: string;
  jibun_address?: string;
  keyword_details?: {
    final_keywords: string[];
  };
}

export interface RouteItem {
  id: number | string;
  title: string;
  description: string;
  date: string;
  isPublic: boolean;
  bakeries: RouteBakery[];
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