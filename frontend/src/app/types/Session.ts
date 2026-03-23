export interface ChatSessionDto {
  sessionId: string;
  status?: "ACTIVE" | "CLAIMED" | "CLOSED" | string;
  createdAt?: string;
}

export interface CreateSessionResponse {
  success: boolean;
  code: string;
  message: string;
  data: ChatSessionDto;
}

export interface ClaimSessionResponse {
  success: boolean;
  code: string;
  message: string;
  data: {
    sessionId: string;
    merged: boolean;
  };
}