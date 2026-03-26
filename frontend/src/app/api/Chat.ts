import { apiFetchWithAuth } from "../../shared/auth/apiFetchWithAuth";
import { buildAuthHeaders } from "./Common";
import type {
  ChatHistoryItem,
  ChatHistoryResponse,
  SendChatMessageRequest,
  SendChatMessageResponse,
} from "../types/Chat";

const normalizeRole = (role: string): "user" | "bot" => {
  const upper = role?.toUpperCase?.() ?? "";
  return upper === "USER" ? "user" : "bot";
};

export const fetchChatHistory = async (
  sessionId: string
): Promise<ChatHistoryItem[]> => {
  const response = await apiFetchWithAuth(`/api/v1/chat/sessions/${sessionId}/history`, {
    method: "GET",
  });

  if (!response.ok) {
    throw new Error("채팅 기록 불러오기 실패");
  }

  const data: ChatHistoryResponse = await response.json();
  return Array.isArray(data?.data?.content) ? data.data.content : [];
};

export const sendChatMessage = async (
  sessionId: string,
  payload: SendChatMessageRequest
): Promise<Response> => {
  return apiFetchWithAuth(`/api/v1/chat/sessions/${sessionId}/messages`, {
    method: "POST",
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

export const mapHistoryToUiMessages = (
  items: ChatHistoryItem[],
  sessionId: string
) => {
  return items.map((item, index) => ({
    id: Date.now() + index,
    session_id: sessionId,
    text: item.content,
    role: normalizeRole(item.role),
    timestamp: item.createdAt ? new Date(item.createdAt) : new Date(),
  }));
};