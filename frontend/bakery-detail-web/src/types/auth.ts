export type CurrentUser = {
  userId: number;
  nickname: string;
  createdAt: string;
  updatedAt: string;
};

export type MeApiResponse = {
  success: boolean;
  message: string;
  data: CurrentUser;
};