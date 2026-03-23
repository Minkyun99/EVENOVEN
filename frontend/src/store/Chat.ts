import { create } from "zustand";
import type { Message, ChatKeywords } from "../app/types/Chat";

interface ChatState {
  sessionId: string | null;
  guestSessionKey: string | null;
  isGuestMode: boolean;
  isGuestLocked: boolean;

  messages: Message[];
  inputValue: string;
  isLoading: boolean;
  searchKeywords: ChatKeywords | null;

  setSessionId: (value: string | null) => void;
  setGuestSessionKey: (value: string | null) => void;
  setIsGuestMode: (value: boolean) => void;
  setIsGuestLocked: (value: boolean) => void;

  setMessages: (messages: Message[]) => void;
  addMessage: (message: Message) => void;
  clearMessages: () => void;

  setInputValue: (value: string) => void;
  setIsLoading: (value: boolean) => void;
  setSearchKeywords: (
    value:
      | ChatKeywords
      | null
      | ((prev: ChatKeywords | null) => ChatKeywords | null)
  ) => void;

  markMessageSaved: (messageId: number) => void;
  resetChatSessionState: () => void;
}

export const useChatStore = create<ChatState>((set) => ({
  sessionId: null,
  guestSessionKey: null,
  isGuestMode: false,
  isGuestLocked: false,

  messages: [],
  inputValue: "",
  isLoading: false,
  searchKeywords: null,

  setSessionId: (value) => set({ sessionId: value }),
  setGuestSessionKey: (value) => set({ guestSessionKey: value }),
  setIsGuestMode: (value) => set({ isGuestMode: value }),
  setIsGuestLocked: (value) => set({ isGuestLocked: value }),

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

  resetChatSessionState: () =>
    set({
      sessionId: null,
      guestSessionKey: null,
      isGuestMode: false,
      isGuestLocked: false,
      messages: [],
      inputValue: "",
      isLoading: false,
      searchKeywords: null,
    }),
}));