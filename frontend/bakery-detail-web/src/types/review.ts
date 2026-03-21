export type ReviewImageUrl = string;

export type ReviewSummary = {
  reviewId: number;
  bakeryId: string;
  userId: number;
  nickname: string;
  rating: number;
  comment: string;
  createdAt: string;
  updatedAt: string;
  images: ReviewImageUrl[];
};

export type ReviewPurchase = {
  name: string;
  price: number;
};

export type ReviewWaitingTime =
  | "UNDER_10_MIN"
  | "UNDER_30_MIN"
  | "OVER_30_MIN"
  | "NO_WAIT";

export type ReviewDetail = {
  reviewId: number;
  bakeryId: string;
  userId: number;
  nickname: string;
  rating: number;
  content: string;
  visitDate: string;
  waitingTime: ReviewWaitingTime;
  purchases: ReviewPurchase[];
  imageUrls: ReviewImageUrl[];
  createdAt: string;
  updatedAt: string;
};

export type ReviewListPage = {
  content: ReviewSummary[];
  page?: number;
  size?: number;
  totalElements?: number;
  totalPages?: number;
  first?: boolean;
  last?: boolean;
};

export type ReviewListApiResponse = {
  success: boolean;
  code?: string;
  message: string;
  data: ReviewListPage;
};

export type ReviewDetailApiResponse = {
  success: boolean;
  code?: string;
  message: string;
  data: ReviewDetail;
};

export type ReviewFormValue = {
  rating: number;
  comment: string;
  imageUrls?: ReviewImageUrl[];
};

export type CreateReviewRequest = {
  rating: number;
  comment: string;
  imageUrls: ReviewImageUrl[];
};

export type UpdateReviewRequest = {
  rating?: number;
  content?: string;
  imageUrls?: ReviewImageUrl[];
};