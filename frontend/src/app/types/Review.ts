export interface PurchaseItem {
  name: string;
  price: number;
}

export type WaitingTime =
  | "NONE"
  | "UNDER_10_MIN"
  | "MIN_10_TO_30"
  | "MIN_30_TO_60"
  | "OVER_60_MIN";


export interface Review {
  reviewId: number;
  bakeryId: string;
  bakeryName?: string;
  userId?: string | number;
  username?: string;
  nickname?: string;
  rating: number;
  comment: string;
  visitDate?: string | null;
  waitingTime?: WaitingTime | null;
  purchases?: PurchaseItem[];
  createdAt?: string;
  updatedAt?: string;
  images: string[];
}

export interface ReviewPage {
  content: Review[];
  page: number;
  size: number;
  totalElements: number;
  totalPages: number;
  hasNext: boolean;
}

export interface CreateReviewRequest {
  bakeryName: string;
  rating: number;
  content: string;
  visitDate: string;
  waitingTime: WaitingTime;
  purchases?: PurchaseItem[];
  imageUrls: string[];
}

export interface UpdateReviewRequest {
  bakeryName: string;
  rating?: number;
  content?: string;
  visitDate?: string | null;
  waitingTime?: WaitingTime | null;
  purchases?: PurchaseItem[];
  imageUrls?: string[];
}