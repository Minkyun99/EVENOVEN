export interface PurchaseItem {
  name: string;
  price: number;
}

export interface CreateReviewRequest {
  rating: number;
  comment: string;
  images?: File[];
}

export interface UpdateReviewRequest {
  rating?: number;
  content?: string;
  visitDate?: string;
  waitingTime?: string;
  purchases?: PurchaseItem[];
  imageUrls?: string[];
}

export interface Review {
  reviewId: number;
  bakeryId?: string | number;
  bakeryName?: string;
  userId?: number;
  username?: string;
  nickname?: string;
  rating: number;
  comment: string;
  visitDate?: string;
  waitingTime?: string;
  purchases?: PurchaseItem[];
  createdAt?: string;
  updatedAt?: string;
  images?: string[];
}

export interface ReviewPage {
  content: Review[];
  page: number;
  size: number;
  totalElements: number;
  totalPages: number;
  hasNext: boolean;
}