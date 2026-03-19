import { create } from "zustand";

export interface Message {
  session_id?: string;
  id: number;
  text: string;
  role: "user" | "bot";
  timestamp: Date;
  recommendations?: any[];
  isSaved?: boolean;
}

export interface Chatmemory {
  id: number;
  role: "user" | "bot";
  content: string;
}

export interface ChatKeywords {
  region?: string;
  district?: string;
  startDate?: string;
  endDate?: string;
  keywords: string[];
  transport?: string;
}

interface ChatState {
  sessionId: string | null;
  messages: Message[];
  inputValue: string;
  isLoading: boolean;
  searchKeywords: ChatKeywords | null;

  setSessionId: (value: string | null) => void;
  setMessages: (messages: Message[]) => void;
  addMessage: (message: Message) => void;
  clearMessages: () => void;

  setInputValue: (value: string) => void;
  setIsLoading: (value: boolean) => void;
  setSearchKeywords: (
    value: ChatKeywords | null | ((prev: ChatKeywords | null) => ChatKeywords | null)
  ) => void;

  markMessageSaved: (messageId: number) => void;
}

export const useChatStore = create<ChatState>((set) => ({
  sessionId: null,
  messages: [],
  inputValue: "",
  isLoading: false,
  searchKeywords: null,

  setSessionId: (value) => set({ sessionId: value }),
  setMessages: (messages) => set({ messages }),
  addMessage: (message) =>
    set((state) => ({
      messages: [...state.messages, message],
    })),
  clearMessages: () => set({ messages: [] }),

  setInputValue: (value) => set({ inputValue: value }),
  setIsLoading: (value) => set({ isLoading: value }),

  setSearchKeywords: (value) =>
    set((state) => ({
      searchKeywords:
        typeof value === "function" ? value(state.searchKeywords) : value,
    })),

  markMessageSaved: (messageId) =>
    set((state) => ({
      messages: state.messages.map((msg) =>
        msg.id === messageId ? { ...msg, isSaved: true } : msg
      ),
    })),
}));