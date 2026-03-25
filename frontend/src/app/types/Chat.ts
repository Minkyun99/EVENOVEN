export interface ChatKeywords {
  region?: string;
  district?: string;
  startDate?: string;
  endDate?: string;
  keywords: string[];
  transport?: string;
}

export interface RecommendationBakery {
  id?: string;
  bakeryId?: string;
  name?: string;
  slug?: string;
  district?: string;
  roadAddress?: string;
  jibunAddress?: string;
  address?: string;
  latitude?: number;
  longitude?: number;
  rating?: number;
  waitingPrediction?: number;
  routeOrder?: number;
  arrivalTime?: string;
  nextDepartureTime?: string;
  stationName?: string;
  stationWalkMinutes?: number;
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

export interface ChatHistoryItem {
  role: string; // USER | ASSISTANT
  content: string;
  createdAt: string;
}

export interface ChatHistoryResponse {
  success: boolean;
  code: string;
  message: string;
  data: {
    content: ChatHistoryItem[];
    page: number;
    size: number;
    totalElements: number;
    totalPages: number;
    hasNext: boolean;
  };
}

export interface SendChatMessageRequest {
  message: string;
  keyword: ChatKeywords;
}

export interface SendChatMessageResponse {
  success: boolean;
  code: string;
  message: string;
  data: {
    sessionId: string;
    userMessage: string;
    assistantMessage: string;
    recommendedBakeries?: RecommendationBakery[];
    createdAt?: string;
  };
}