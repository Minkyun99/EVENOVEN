export interface RouteBakery {
  id?: number | string;
  name: string;
  rating?: number;
  address?: string;
  specialty?: string;
  category?: string;
  district?: string;
  roadAddress?: string;
  latitude?: number;
  longitude?: number;
}

export interface RouteItem {
  id: number | string;
  title: string;
  description: string;
  date: string;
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