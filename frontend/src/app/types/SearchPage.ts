export interface Bakery {
  id: string;
  name: string;
  category: string;
  district: string;
  roadAddress: string;
  latitude: number;
  longitude: number;
  rating: number;
}

export interface SuggestionResponse {
  success: boolean;
  message: string;
  data: string[];
}

export interface BakerySearchResponse {
  success: boolean;
  message: string;
  data: {
    content: Bakery[];
    page: number;
    size: number;
    totalElements: number;
    totalPages: number;
    hasNext: boolean;
  };
}

export interface UserSummary {
  userId: number;
  nickname: string;
}

export interface UserSearchResponse {
  success: boolean;
  message: string;
  data: {
    content: UserSummary[];
    page: number;
    size: number;
    totalElements: number;
    totalPages: number;
    hasNext: boolean;
  };
}