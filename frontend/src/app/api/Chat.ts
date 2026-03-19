import { buildAuthHeaders } from "./Common";
import type {
  ChatMemory,
  SendChatMessageRequest,
  SendChatMessageResponse,
} from "../types/Chat";

export const fetchChatHistory = async (
  sessionId: string
): Promise<ChatMemory[]> => {
  const response = await fetch(`/api/v1/chat/sessions/${sessionId}/history`, {
    method: "GET",
    headers: buildAuthHeaders(),
  });

  if (!response.ok) {
    throw new Error("채팅 기록 불러오기 실패");
  }

  return response.json();
};

export const sendChatMessage = async (
  sessionId: string,
  payload: SendChatMessageRequest
): Promise<Response> => {
  return fetch(`/api/v1/chat/sessions/${sessionId}/message`, {
    method: "POST",
    headers: buildAuthHeaders(),
    body: JSON.stringify(payload),
  });
};

export const parseChatResponse = async (
  response: Response
): Promise<SendChatMessageResponse> => {
  if (!response.ok) {
    throw new Error(`메시지 전송 실패: ${response.status}`);
  }

  return response.json();
};