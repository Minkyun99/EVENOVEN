// ── 타입 정의 ─────────────────────────────────────────────────────────────────

export interface ParsedBakeryRouteCard {
  rank: number;
  name: string;
  id?: string;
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

/** 1일차~3일차 각각의 루트 */
export interface ParsedBakeryRouteDay {
  day: number;
  date?: string;
  /** 매장 간 이동 시간 합계 (AI 텍스트 파싱값, 전체 소요 시간 아님) */
  totalMoveMinutes?: number;
  totalWaitMinutes?: number;
  /** 실제 총 소요 시간(분): assumedStartTime ~ 마지막 빵집 nextDepartureTime */
  totalDurationMinutes?: number;
  /** "5시간 44분" 또는 "44분" 형태 표시용 */
  durationText?: string;
  bakeries: ParsedBakeryRouteCard[];
}

export interface ParsedBakeryRouteResponse {
  intro?: string;
  /** 응답에서 파싱한 지역 (예: "대전 중구") */
  region?: string;
  visitDate?: string;
  assumedStartTime?: string;
  totalCount?: number;
  routeReason?: string[];
  totalMoveMinutes?: number;
  totalWaitMinutes?: number;
  /** 실제 총 소요 시간(분) */
  totalDurationMinutes?: number;
  /** "5시간 44분" 또는 "44분" 형태 표시용 */
  durationText?: string;
  /** 단일 답변 호환용 flat 배열 (days[0].bakeries와 동일) */
  bakeries: ParsedBakeryRouteCard[];
  /** 다일차 루트. 1일짜리도 days.length === 1 */
  days: ParsedBakeryRouteDay[];
  rawText: string;
}

// ── 내부 유틸 ─────────────────────────────────────────────────────────────────

const clean = (text: string) =>
  text.replace(/\r/g, "").replace(/""/g, '"').trim();

function parseBakerySection(
  rankStr: string,
  nameRaw: string,
  body: string
): ParsedBakeryRouteCard {
  const rank = Number(rankStr);
  const name = nameRaw.split("—")[0].trim();
  const card: ParsedBakeryRouteCard = { rank, name };

  const idMatch = body.match(/bakery_id:\s*([a-fA-F0-9-]+)/i);
  if (idMatch) card.bakeryId = idMatch[1];

  const coordsMatch =
    body.match(/📍\s*좌표:\s*lat=([0-9.]+),\s*lon=([0-9.]+)/) ||
    body.match(/📍\s*좌표:\s*lat=([0-9.]+)\s*,\s*lon=([0-9.]+)/);
  if (coordsMatch) {
    card.lat = Number(coordsMatch[1]);
    card.lon = Number(coordsMatch[2]);
  }

  const ratingMatch = body.match(/⭐\s*통합\s*평점\s*[:\s]*([0-9.]+)\s*\/\s*5\.00/);
  if (ratingMatch) card.rating = Number(ratingMatch[1]);

  const reviewMatch = body.match(/(?:🧾|🧺)\s*리뷰\s*규모\s*[:\s]*([^\n]+)/);
  if (reviewMatch) card.reviewCountText = reviewMatch[1].trim();

  const popularityMatch = body.match(/🔥\s*인기도\s*점수\s*[:\s]*([0-9.]+)\s*\/\s*10\.00/);
  if (popularityMatch) card.popularityScore = Number(popularityMatch[1]);

  const addressMatch =
    body.match(/📡\s*도로명\s*주소\s*[:\s]*([^\n]+)/) ||
    body.match(/-\s*주소\s*[:\s]*([^\n]+)/);
  if (addressMatch) card.address = addressMatch[1].trim();

  const mapUrlMatch = body.match(/🔗\s*카카오맵\s*링크\s*[:\s]*(https?:\/\/[^\s]+)/);
  if (mapUrlMatch) card.kakaoMapUrl = mapUrlMatch[1];

  const arrivalMatch = body.match(/(?:예상\s*)?도착\s*시각\s*[:\s]*([0-9]{1,2}:[0-9]{2})/);
  if (arrivalMatch) card.arrivalTime = arrivalMatch[1];

  const departureMatch = body.match(
    /(?:→|➡|다음\s*)?이동\s*시작\s*시각\s*[:\s]*([0-9]{1,2}:[0-9]{2})/
  );
  if (departureMatch) card.nextDepartureTime = departureMatch[1];

  const stayMatch = body.match(/-\s*매장\s*체류\s*시간\s*[:\s]*약\s*(\d+)분/);
  if (stayMatch) card.stayMinutes = Number(stayMatch[1]);

  const waitMatch = body.match(/-\s*줄\s*서는\s*시간\s*[:\s]*약\s*(\d+)분/);
  if (waitMatch) card.waitMinutes = Number(waitMatch[1]);

  const moveMatch =
    body.match(/이전\s*매장에서\s*이동\s*[:\s]*약\s*(\d+)분/) ||
    body.match(/출발지에서\s*약\s*(\d+)분/);

  if (moveMatch) {
    card.fromPrevMinutes = Number(moveMatch[1]);
  }

  if (card.address) {
    const districtMatch = card.address.match(/([가-힣]+구|[가-힣]+읍)/);
    if (districtMatch) card.district = districtMatch[1];
  }

  return card;
}

function parseBakeriesFromBlock(block: string): ParsedBakeryRouteCard[] {
  const sectionRegex =
    /(?:🥖\s*)?추천\s*(\d+):\s*([^\n]+)[\s\S]*?(?=(?:🥖\s*)?추천\s*\d+:|\[이동 해설\]|$)/g;
  return [...block.matchAll(sectionRegex)].map((m) =>
    parseBakerySection(m[1], m[2], m[0])
  );
}

function parseDaySummary(block: string) {
  const moveMatch = block.match(/매장\s*간\s*이동\s*시간\s*합계.*약\s*(\d+)분/);
  const waitMatch = block.match(/줄\s*서는\s*시간.*약\s*(\d+)분/);
  return {
    totalMoveMinutes: moveMatch ? Number(moveMatch[1]) : undefined,
    totalWaitMinutes: waitMatch ? Number(waitMatch[1]) : undefined,
  };
}

// 도책/출발 시간 계산 로직
function parseTimeToMinutes(value?: string): number | undefined {
  if (!value) return undefined;

  const match = value.match(/^(\d{1,2}):(\d{2})$/);
  if (!match) return undefined;

  const hour = Number(match[1]);
  const minute = Number(match[2]);

  if (Number.isNaN(hour) || Number.isNaN(minute)) return undefined;

  return hour * 60 + minute;
}

function formatMinutesToTime(totalMinutes?: number): string | undefined {
  if (totalMinutes === undefined) return undefined;

  const normalized = ((totalMinutes % (24 * 60)) + (24 * 60)) % (24 * 60);
  const hour = Math.floor(normalized / 60);
  const minute = normalized % 60;

  return `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
}

function applyComputedTimesToDay(
  bakeries: ParsedBakeryRouteCard[],
  startTime?: string
): ParsedBakeryRouteCard[] {
  const startMinutes = parseTimeToMinutes(startTime);

  if (startMinutes === undefined) {
    return bakeries;
  }

  let cursor = startMinutes;

  return bakeries.map((card, index) => {
    const moveMinutes =
      typeof card.fromPrevMinutes === "number" ? card.fromPrevMinutes : 0;
    const waitMinutes =
      typeof card.waitMinutes === "number" ? card.waitMinutes : 0;
    const stayMinutes =
      typeof card.stayMinutes === "number" ? card.stayMinutes : 0;

    const arrivalMinutes =
      parseTimeToMinutes(card.arrivalTime) ??
      (index === 0 ? cursor + moveMinutes : cursor + moveMinutes);

    const departureMinutes =
      parseTimeToMinutes(card.nextDepartureTime) ??
      (arrivalMinutes + waitMinutes + stayMinutes);

    cursor = departureMinutes;

    return {
      ...card,
      arrivalTime: card.arrivalTime ?? formatMinutesToTime(arrivalMinutes),
      nextDepartureTime:
        card.nextDepartureTime ?? formatMinutesToTime(departureMinutes),
    };
  });
}

// ── 소요 시간 계산 ────────────────────────────────────────────────────────────

/** 분 → "5시간 44분" / "44분" / "1시간" */
function formatDuration(minutes: number): string {
  if (minutes < 60) return `${minutes}분`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m === 0 ? `${h}시간` : `${h}시간 ${m}분`;
}

/**
 * 총 소요 시간 계산
 * = assumedStartTime(출발) ~ 마지막 bakery.nextDepartureTime
 * ex) 10:00 ~ 15:44 → 344분 → "5시간 44분"
 */
function computeDayDuration(
  bakeries: ParsedBakeryRouteCard[],
  startTime?: string
): { totalDurationMinutes?: number; durationText?: string } {
  if (!startTime || bakeries.length === 0) return {};
  const lastBakery = bakeries[bakeries.length - 1];
  const endTimeStr = lastBakery.nextDepartureTime ?? lastBakery.arrivalTime;
  if (!endTimeStr) return {};
  const toMin = (t: string) => {
    const [h, m] = t.split(":").map(Number);
    return Number.isNaN(h) || Number.isNaN(m) ? undefined : h * 60 + m;
  };
  const startMin = toMin(startTime);
  const endMin = toMin(endTimeStr);
  if (startMin === undefined || endMin === undefined) return {};
  const diff = endMin >= startMin ? endMin - startMin : endMin + 1440 - startMin;
  return { totalDurationMinutes: diff, durationText: formatDuration(diff) };
}

// ── 메인 파서 ─────────────────────────────────────────────────────────────────

export function parseBakeryRouteResponse(
  rawText: string
): ParsedBakeryRouteResponse {
  const text = clean(rawText);

  const result: ParsedBakeryRouteResponse = {
    rawText,
    bakeries: [],
    days: [],
    routeReason: [],
  };

  // 지역 파싱 ("대전 중구 기준" / "서울 종로구 기준")
  const regionMatch = text.match(
    /([가-힣]+(?:특별시|광역시|자치시|특별자치시|도|특별자치도|시))\s+([가-힣]+(?:구|군|시))\s*기준/
  );
  if (regionMatch) {
    result.region = `${regionMatch[1]} ${regionMatch[2]}`;
  }

  const visitDateMatch = text.match(/(\d{4}-\d{2}-\d{2})/);
  if (visitDateMatch) result.visitDate = visitDateMatch[1];

  const assumedStartMatch = text.match(/출발\s*시각\s*([0-9]{1,2}:[0-9]{2})/);
  if (assumedStartMatch) result.assumedStartTime = assumedStartMatch[1];

  const totalCountMatch = text.match(/총\s*(\d+)곳\s*기준/);
  if (totalCountMatch) result.totalCount = Number(totalCountMatch[1]);

  const routeReasonBlock = text.match(/\[이동 해설\]([\s\S]*?)$/);
  if (routeReasonBlock) {
    result.routeReason = routeReasonBlock[1]
      .split("\n")
      .map((l) => l.trim())
      .filter((l) => l.startsWith("-"))
      .map((l) => l.replace(/^-+\s*/, ""));
  }

  // 다일차 분리: "📅 [1일차 (2026-03-28)] 추천 루트"
  const DAY_HEADER_RE = /\[(\d+)일차\s*추천\s*루트\]/g;
  const dayHeaders = [...text.matchAll(DAY_HEADER_RE)];


  if (dayHeaders.length > 0) {
    dayHeaders.forEach((header, i) => {
      const blockStart = (header.index ?? 0) + header[0].length;
      const blockEnd =
        i + 1 < dayHeaders.length
          ? (dayHeaders[i + 1].index ?? text.length)
          : text.length;

      const block = text.slice(blockStart, blockEnd);

      const dateMatch = block.match(/-\s*방문\s*날짜\s*:\s*(\d{4}-\d{2}-\d{2})/);
      const date = dateMatch?.[1];

      const { totalMoveMinutes, totalWaitMinutes } = parseDaySummary(block);

      const parsedBakeries = parseBakeriesFromBlock(block);
      const enrichedBakeries = applyComputedTimesToDay(
        parsedBakeries,
        result.assumedStartTime
      );

      const { totalDurationMinutes, durationText } = computeDayDuration(
        enrichedBakeries,
        result.assumedStartTime
      );

      result.days.push({
        day: Number(header[1]),
        date,
        totalMoveMinutes,
        totalWaitMinutes,
        totalDurationMinutes,
        durationText,
        bakeries: enrichedBakeries,
      });
    });

    result.bakeries = result.days[0]?.bakeries ?? [];
    result.totalMoveMinutes = result.days[0]?.totalMoveMinutes;
    result.totalWaitMinutes = result.days[0]?.totalWaitMinutes;
    result.totalDurationMinutes = result.days[0]?.totalDurationMinutes;
    result.durationText = result.days[0]?.durationText;
  } else {
    // 단일일 (기존 형식)
    const { totalMoveMinutes, totalWaitMinutes } = parseDaySummary(text);
    result.totalMoveMinutes = totalMoveMinutes;
    result.totalWaitMinutes = totalWaitMinutes;
    const parsedBakeries = parseBakeriesFromBlock(text);
    const enrichedBakeries = applyComputedTimesToDay(
      parsedBakeries,
      result.assumedStartTime
    );

    const { totalDurationMinutes: singleDur, durationText: singleText } =
      computeDayDuration(enrichedBakeries, result.assumedStartTime);

    result.bakeries = enrichedBakeries;
    result.totalDurationMinutes = singleDur;
    result.durationText = singleText;
    result.days = [{
      day: 1,
      date: result.visitDate,
      totalMoveMinutes,
      totalWaitMinutes,
      totalDurationMinutes: singleDur,
      durationText: singleText,
      bakeries: enrichedBakeries,
    }];
  }

  return result;
}