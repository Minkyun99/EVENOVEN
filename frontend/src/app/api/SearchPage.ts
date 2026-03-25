import type {
  SuggestionResponse,
  BakerySearchResponse,
  UserSearchResponse,
} from "../types/SearchPage";
import { buildAuthHeaders } from "./Common";

export const fetchSearchSuggestions = async (
  keyword: string,
  size: number = 5
): Promise<SuggestionResponse> => {
  const trimmedKeyword = keyword.trim();

  if (trimmedKeyword.length < 1) {
    return {
      success: true,
      message: "빈 검색어",
      data: [],
    };
  }

  const params = new URLSearchParams({
    keyword: trimmedKeyword,
    size: String(size),
  });

  const response = await fetch(
    `/api/v1/search/suggestions?${params.toString()}`,
    {
      method: "GET",
      headers: {
        ...buildAuthHeaders(false),
        Accept: "application/json",
      },
    }
  );

  if (!response.ok) {
    throw new Error(`자동완성 요청 실패: ${response.status}`);
  }

  return response.json();
};

export const fetchUserByNickname = async (
  keyword: string,
  page: number = 0,
  size: number = 5
): Promise<UserSearchResponse> => {
  const trimmedKeyword = keyword.trim();

  if (trimmedKeyword.length < 1) {
    return {
      success: true,
      message: "빈 검색어",
      data: {
        content: [],
        page: 0,
        size,
        totalElements: 0,
        totalPages: 0,
        hasNext: false,
      },
    };
  }

  const params = new URLSearchParams({
    keyword: trimmedKeyword,
    page: String(page),
    size: String(size),
  });

  const response = await fetch(
    `/api/v1/search/users?${params.toString()}`,
    {
      method: "GET",
      headers: {
        ...buildAuthHeaders(false),
        Accept: "application/json",
      },
    }
  );

  if (!response.ok) {
    throw new Error(`사용자 검색 요청 실패: ${response.status}`);
  }

  return response.json();
};

export const fetchBakeriesByKeyword = async (
  keyword: string,
  page: number = 0,
  size: number = 5
): Promise<BakerySearchResponse> => {
  const trimmedKeyword = keyword.trim();

  if (trimmedKeyword.length < 1) {
    return {
      success: true,
      message: "빈 검색어",
      data: {
        content: [],
        page: 0,
        size,
        totalElements: 0,
        totalPages: 0,
        hasNext: false,
      },
    };
  }

  const params = new URLSearchParams({
    keyword: trimmedKeyword,
    page: String(page),
    size: String(size),
  });

  const response = await fetch(
    `/api/v1/search/bakeries?${params.toString()}`,
    {
      method: "GET",
      headers: {
        ...buildAuthHeaders(false),
        Accept: "application/json",
      },
    }
  );

  if (!response.ok) {
    throw new Error(`빵집 검색 요청 실패: ${response.status}`);
  }

  return response.json();
};