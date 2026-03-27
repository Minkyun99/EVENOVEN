export interface ParsedBakeryRouteCard {
  rank: number;
  name: string;
  id?: string
  bakeryId?: string;
  lat?: number;
  lon?: number;
  rating?: number;
  reviewCountText?: string;
  popularityScore?: number;

  district?: string;
  address?: string;
  kakaoMapUrl?: string;

  stationName?: string;
  stationWalkMinutes?: number;

  fromPrevMode?: "walk" | "transit";
  fromPrevDistanceKm?: number;
  fromPrevMinutes?: number;
  fromPrevRouteUrl?: string;

  waitMinutes?: number;
  openWaitMinutes?: number;
  stayMinutes?: number;

  arrivalTime?: string;
  nextDepartureTime?: string;

  keywords?: string[];
  comment?: string;
}

export interface ParsedBakeryRouteResponse {
  intro?: string;
  visitDate?: string;
  assumedStartTime?: string;
  totalCount?: number;
  routeReason?: string[];
  totalMoveMinutes?: number;
  totalWaitMinutes?: number;
  bakeries: ParsedBakeryRouteCard[];
  rawText: string;
}

const clean = (text: string) =>
  text.replace(/\r/g, "").replace(/""/g, '"').trim();

export function parseBakeryRouteResponse(
  rawText: string
): ParsedBakeryRouteResponse {
  const text = clean(rawText);

  const result: ParsedBakeryRouteResponse = {
    rawText,
    bakeries: [],
    routeReason: [],
  };

  // 1. 상단 요약 정보 파싱
  const introEndIndex = text.indexOf("[방문 순서 추천]");
  if (introEndIndex > -1) {
    result.intro = text.slice(0, introEndIndex).trim();
  }

  const visitDateMatch = text.match(/(\d{4}-\d{2}-\d{2})/);
  if (visitDateMatch) {
    result.visitDate = visitDateMatch[1];
  }

  const assumedStartMatch = text.match(/출발\s*시각\s*([0-9]{1,2}:[0-9]{2})/);
  if (assumedStartMatch) {
    result.assumedStartTime = assumedStartMatch[1];
  }

  const totalCountMatch = text.match(/총\s*(\d+)곳\s*기준/);
  if (totalCountMatch) {
    result.totalCount = Number(totalCountMatch[1]);
  }

  const totalMoveMatch = text.match(/매장\s*간\s*이동\s*시간\s*합계.*약\s*(\d+)분/);
  if (totalMoveMatch) {
    result.totalMoveMinutes = Number(totalMoveMatch[1]);
  }

  const totalWaitMatch = text.match(/줄\s*서는\s*시간.*약\s*(\d+)분/);
  if (totalWaitMatch) {
    result.totalWaitMinutes = Number(totalWaitMatch[1]);
  }

  // 2. 이동 해설 파싱
  const routeReasonBlock = text.match(/\[이동 해설\]([\s\S]*?)$/);
  if (routeReasonBlock) {
    result.routeReason = routeReasonBlock[1]
      .split("\n")
      .map((line) => line.trim())
      .filter((line) => line.startsWith("-"))
      .map((line) => line.replace(/^-+\s*/, ""));
  }

  // 3. 개별 빵집 섹션 분할
  // '추천 1:' 또는 '🥖 추천 1:' 형태를 기준으로 자릅니다.
  const sectionRegex = /(?:🥖\s*)?추천\s*(\d+):\s*([^\n]+)[\s\S]*?(?=(?:🥖\s*)?추천\s*\d+:|\[이동 해설\]|$)/g;
  const sections = [...text.matchAll(sectionRegex)];

  result.bakeries = sections.map((match) => {
    const rank = Number(match[1]);
    // 이름 뒤에 붙는 '—' 설명 제거 (예: "베이커리하우스 — 출발지에서...")
    const name = match[2].split("—")[0].trim();
    const body = match[0];

    const card: ParsedBakeryRouteCard = { rank, name };

    // ID 파싱 (🆔 아이콘 대응)
    const idMatch = body.match(/\s*bakery_id:\s*([a-fA-F0-9-]+)/i);
    if (idMatch) card.bakeryId = idMatch[1];

    // 좌표 파싱 (📍)
    const coordsMatch = body.match(/📍\s*좌표:\s*lat=([0-9.]+),\s*lon=([0-9.]+)/) ||
      body.match(/📍\s*좌표:\s*lat=([0-9.]+)\s*,\s*lon=([0-9.]+)/);
    if (coordsMatch) {
      card.lat = Number(coordsMatch[1]);
      card.lon = Number(coordsMatch[2]);
    }

    // 평점 파싱 (⭐) - 콜론 유무 및 공백 유연하게 처리
    const ratingMatch = body.match(/⭐\s*통합\s*평점\s*[:\s]*([0-9.]+)\s*\/\s*5\.00/);
    if (ratingMatch) card.rating = Number(ratingMatch[1]);

    // 리뷰 규모 (🧾)
    const reviewMatch = body.match(/(?:🧾|🧺|🧾)\s*리뷰\s*규모\s*[:\s]*([^\n]+)/);
    if (reviewMatch) card.reviewCountText = reviewMatch[1].trim();

    // 인기도 (🔥)
    const popularityMatch = body.match(/🔥\s*인기도\s*점수\s*[:\s]*([0-9.]+)\s*\/\s*10\.00/);
    if (popularityMatch) card.popularityScore = Number(popularityMatch[1]);

    // 도로명 주소 (📡)
    const addressMatch = body.match(/(?:📡|📡)\s*도로명\s*주소\s*[:\s]*([^\n]+)/) ||
      body.match(/-\s*주소\s*[:\s]*([^\n]+)/);
    if (addressMatch) card.address = addressMatch[1].trim();

    // 카카오맵 링크 (🔗)
    const mapUrlMatch = body.match(/(?:🔗|🔗)\s*카카오맵\s*링크\s*[:\s]*(https?:\/\/[^\s]+)/);
    if (mapUrlMatch) card.kakaoMapUrl = mapUrlMatch[1];

    // 시간 계획 파싱 (도착/출발/체류)
    // AI 응답의 들여쓰기와 하이픈(-) 구조에 맞춤
    const arrivalMatch = body.match(/-\s*(?:예상\s*)?도착\s*(?:시각)?\s*[:\s]*([0-9]{1,2}:[0-9]{2})/);
    if (arrivalMatch) card.arrivalTime = arrivalMatch[1];

    const departureMatch = body.match(/-\s*(?:다음\s*)?이동\s*시작\s*(?:시각)?\s*[:\s]*([0-9]{1,2}:[0-9]{2})/);
    if (departureMatch) card.nextDepartureTime = departureMatch[1];

    const stayMatch = body.match(/-\s*매장\s*체류\s*시간\s*[:\s]*약\s*(\d+)분/);
    if (stayMatch) card.stayMinutes = Number(stayMatch[1]);

    // 이전 매장에서의 이동 시간
    const moveMatch = body.match(/이전\s*매장에서\s*이동\s*[:\s]*약\s*(\d+)분/);
    if (moveMatch) card.fromPrevMinutes = Number(moveMatch[1]);

    // 주소 기반 자치구 추출
    if (card.address) {
      const districtMatch = card.address.match(/([가-힣]+구|[가-힣]+읍)/);
      if (districtMatch) card.district = districtMatch[1];
    }

    return card;
  });

  return result;
}