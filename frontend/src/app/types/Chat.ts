export interface ChatKeywords {
  region?: string;
  district?: string;
  startDate?: string;
  endDate?: string;
  keywords: string[];
  transport?: string;
}

export interface RecommendationBakery {
  id?: number | string;
  name: string;
  slug?: string;
  rating?: number;
  road_address?: string;
  jibun_address?: string;
  specialty?: string;
  category?: string;
  district?: string;
  latitude?: number | string;
  longitude?: number | string;
}

export interface Message {
  id: number;
  session_id?: string;
  text: string;
  role: "user" | "bot";
  timestamp: Date;
  recommendations?: RecommendationBakery[];
  isSaved?: boolean;
}

export interface ChatMemory {
  id: number;
  content: string;
  role: "user" | "bot";
}

export interface SendChatMessageRequest {
  content: string;
  role: "user" | "bot";
  keywords: ChatKeywords;
  timestamp: Date;
}

export interface SendChatMessageResponse {
  content?: string;
  message?: string;
  recommendations?: RecommendationBakery[];
}