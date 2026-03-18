export type Review = {
  reviewId: number;
  userId: number;
  nickname: string;
  rating: number;
  comment: string;
  createdAt: string;
  updatedAt: string;
  images?: string[];
};

export type ReviewListApiResponse = {
  success: boolean;
  message: string;
  data: Review[];
};

export type ReviewDetailApiResponse = {
  success: boolean;
  message: string;
  data: Review;
};

export type CreateReviewRequest = {
  rating: number;
  comment: string;
};

export type UpdateReviewRequest = {
  rating?: number;
  comment?: string;
};