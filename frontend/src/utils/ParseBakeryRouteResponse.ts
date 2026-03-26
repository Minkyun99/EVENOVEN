export interface ParsedBakeryRouteCard {
  rank: number;
  name: string;
  bakeryId?: string; // 추가
  lat?: number;      // 추가
  lon?: number;      // 추가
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

  const introEndIndex = text.indexOf("[방문 순서 추천]");
  if (introEndIndex > -1) {
    result.intro = text.slice(0, introEndIndex).trim();
  }

  const visitDateMatch = text.match(/(\d{4}-\d{2}-\d{2})/);
  if (visitDateMatch) {
    result.visitDate = visitDateMatch[1];
  }

  const assumedStartMatch =
    text.match(/출발 시각\s*:?\s*([0-9]{1,2}:[0-9]{2})/) ||
    text.match(/기준\s*\/\s*출발 시각\s*([0-9]{1,2}:[0-9]{2})/);
  if (assumedStartMatch) {
    result.assumedStartTime = assumedStartMatch[1];
  }

  const totalCountMatch = text.match(/총\s*(\d+)곳\s*기준/);
  if (totalCountMatch) {
    result.totalCount = Number(totalCountMatch[1]);
  }

  const totalMoveMatch = text.match(/매장 간 이동 시간 합계\(대략\):\s*약\s*(\d+)분/);
  if (totalMoveMatch) {
    result.totalMoveMinutes = Number(totalMoveMatch[1]);
  }

  const totalWaitMatch = text.match(
    /줄 서는 시간\(오픈 대기 포함, 대략\):\s*약\s*(\d+)분/
  );
  if (totalWaitMatch) {
    result.totalWaitMinutes = Number(totalWaitMatch[1]);
  }

  const routeReasonBlock = text.match(/\[이동 해설\]([\s\S]*?)$/);
  if (routeReasonBlock) {
    result.routeReason = routeReasonBlock[1]
      .split("\n")
      .map((line) => line.trim())
      .filter((line) => line.startsWith("-"))
      .map((line) => line.replace(/^-+\s*/, ""));
  }

  const sectionRegex =
    /🥖\s*추천\s*(\d+):\s*([^\n]+)[\s\S]*?(?=🥖\s*추천\s*\d+:|\[이동 해설\]|$)/g;

  const sections = [...text.matchAll(sectionRegex)];

  result.bakeries = sections.map((match) => {
    const rank = Number(match[1]);
    const name = match[2].trim();
    const body = match[0];

    const card: ParsedBakeryRouteCard = {
      rank,
      name,
    };

    // --- 신규 필드 파싱 추가 ---
    // 1. bakery_id 추출
    const idMatch = body.match(/🆔\s*bakery_id:\s*([a-fA-F0-9-]+)/);
    if (idMatch) {
      card.bakeryId = idMatch[1];
    }

    // 2. 좌표(lat, lon) 추출
    const coordsMatch = body.match(/📍\s*좌표:\s*lat=([0-9.]+),\s*lon=([0-9.]+)/);
    if (coordsMatch) {
      card.lat = Number(coordsMatch[1]);
      card.lon = Number(coordsMatch[2]);
    }
    // -----------------------

    const ratingMatch = body.match(/⭐\s*통합 평점:\s*([0-9.]+)\s*\/\s*5\.00/);
    if (ratingMatch) {
      card.rating = Number(ratingMatch[1]);
    }

    const reviewCountMatch = body.match(/🧾\s*리뷰 규모:\s*([^\n]+)/);
    if (reviewCountMatch) {
      card.reviewCountText = reviewCountMatch[1].trim();
    }

    const popularityMatch = body.match(/🔥\s*인기도 점수:\s*([0-9.]+)\s*\/\s*10\.00/);
    if (popularityMatch) {
      card.popularityScore = Number(popularityMatch[1]);
    }

    const addressMatch =
      body.match(/📡\s*도로명 주소:\s*([^\n]+)/) ||
      body.match(/-\s*주소:\s*([^\n]+)/);
    if (addressMatch) {
      card.address = addressMatch[1].trim();
    }

    const mapUrlMatch = body.match(/🔗\s*카카오맵 링크:\s*(https?:\/\/[^\s]+)/);
    if (mapUrlMatch) {
      card.kakaoMapUrl = mapUrlMatch[1];
    }

    const waitMatch = body.match(/평균 예상 대기시간:\s*약\s*([0-9]+)분/);
    if (waitMatch) {
      card.waitMinutes = Number(waitMatch[1]);
    }

    const arrivalMatch =
      body.match(/(?:예상 )?도착 시각\s*:?\s*([0-9]{1,2}:[0-9]{2})/) ||
      body.match(/⏰\s*도착:\s*([0-9]{1,2}:[0-9]{2})/);
    if (arrivalMatch) {
      card.arrivalTime = arrivalMatch[1];
    }

    const openWaitMatch = body.match(/오픈까지 대기:\s*약\s*([0-9]+)분/);
    if (openWaitMatch) {
      card.openWaitMinutes = Number(openWaitMatch[1]);
    }

    const stayMatch = body.match(/매장 체류 시간:\s*약\s*([0-9]+)분/);
    if (stayMatch) {
      card.stayMinutes = Number(stayMatch[1]);
    }

    const nextDepartureMatch =
      body.match(/(?:다음 )?이동 시작 시각\s*:?\s*([0-9]{1,2}:[0-9]{2})/) ||
      body.match(/🏃\s*출발:\s*([0-9]{1,2}:[0-9]{2})/);
    if (nextDepartureMatch) {
      card.nextDepartureTime = nextDepartureMatch[1];
    }

    // 주소 기반 자치구 추출 (기존 로직 유지하되 안전하게 처리)
    if (card.address) {
      const districtMatch = card.address.match(/([가-힣]+구|[가-힣]+읍)/);
      if (districtMatch) {
        card.district = districtMatch[1];
      }
    }

    return card;
  });

  return result;
}