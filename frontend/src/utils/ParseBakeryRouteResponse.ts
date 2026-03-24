export interface ParsedBakeryRouteCard {
  rank: number;
  name: string;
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

  const visitDateMatch = text.match(/방문 기간\/시간\((\d{4}-\d{2}-\d{2})/);
  if (visitDateMatch) {
    result.visitDate = visitDateMatch[1];
  }

  const assumedStartMatch = text.match(
    /방문 시작 시각을\s*오전\s*([0-9:]+)\s*기준으로 가정/
  );
  if (assumedStartMatch) {
    result.assumedStartTime = `오전 ${assumedStartMatch[1]}`;
  }

  const totalCountMatch = text.match(/총\s*(\d+)곳의 빵집을 추천드립니다/);
  if (totalCountMatch) {
    result.totalCount = Number(totalCountMatch[1]);
  }

  const introMatch = text.match(
    /안녕하세요[\s\S]*?요청하신 방문 기간\/시간[\s\S]*?아래와 같이 코스를 구성했습니다\./
  );
  if (introMatch) {
    result.intro = introMatch[0].trim();
  }

  const totalMoveMatch = text.match(/매장 간 이동 시간 합계\(대략\): 약\s*(\d+)분/);
  if (totalMoveMatch) {
    result.totalMoveMinutes = Number(totalMoveMatch[1]);
  }

  const totalWaitMatch = text.match(
    /줄 서는 시간\(오픈 대기 포함, 대략\): 약\s*(\d+)분/
  );
  if (totalWaitMatch) {
    result.totalWaitMinutes = Number(totalWaitMatch[1]);
  }

  const reasonBlockMatch = text.match(
    /🧾 이 코스를 이렇게 짠 이유[\s\S]*?(?=⏱️ 예상 소요 시간 요약|$)/
  );
  if (reasonBlockMatch) {
    result.routeReason = reasonBlockMatch[0]
      .split("\n")
      .map((line) => line.trim())
      .filter((line) => line.startsWith("-"))
      .map((line) => line.replace(/^-+\s*/, ""));
  }

  const sectionRegex =
    /🥖 추천\s*(\d+):\s*([^\n]+)[\s\S]*?(?=🥖 추천\s*\d+:|🧾 이 코스를 이렇게 짠 이유|$)/g;

  const sections = [...text.matchAll(sectionRegex)];

  result.bakeries = sections.map((match) => {
    const rank = Number(match[1]);
    const name = match[2].trim();
    const body = match[0];

    const card: ParsedBakeryRouteCard = {
      rank,
      name,
    };

    const ratingMatch = body.match(
      /통합 평점\(추정\):\s*([0-9.]+)점\s*\/\s*리뷰 규모:\s*([0-9,]+건 수준).*?인기도 점수:\s*([0-9.]+)/
    );
    if (ratingMatch) {
      card.rating = Number(ratingMatch[1]);
      card.reviewCountText = ratingMatch[2];
      card.popularityScore = Number(ratingMatch[3]);
    }

    const districtMatch = body.match(/📍 위치:\s*([^\n]+)/);
    if (districtMatch) {
      card.district = districtMatch[1].trim();
    }

    const addressMatch = body.match(/📡 도로명 주소:\s*([^\n]+)/);
    if (addressMatch) {
      card.address = addressMatch[1].trim();
    }

    const mapUrlMatch = body.match(/🔗 빵집 위치\(카카오맵\):\s*(https?:\/\/[^\s]+)/);
    if (mapUrlMatch) {
      card.kakaoMapUrl = mapUrlMatch[1];
    }

    const stationMatch = body.match(
      /🚇 지하철:\s*'([^']+)'.*?도보 약\s*([0-9]+)분/
    );
    if (stationMatch) {
      card.stationName = stationMatch[1];
      card.stationWalkMinutes = Number(stationMatch[2]);
    }

    const walkPrevMatch = body.match(/➡ 이전 추천 매장 → 여기까지:\s*도보 약\s*([0-9]+)분/);
    if (walkPrevMatch) {
      card.fromPrevMode = "walk";
      card.fromPrevMinutes = Number(walkPrevMatch[1]);
    }

    const transitPrevMatch = body.match(
      /➡ 이전 추천 매장 → 여기까지:\s*약\s*([0-9.]+)km\s*\/\s*예상\s*([0-9]+)분\s*\(대중교통\)/
    );
    if (transitPrevMatch) {
      card.fromPrevMode = "transit";
      card.fromPrevDistanceKm = Number(transitPrevMatch[1]);
      card.fromPrevMinutes = Number(transitPrevMatch[2]);
    }

    const prevRouteUrlMatch = body.match(
      /(?:도보 동선|대중교통 길찾기)\(카카오맵\):\s*(https?:\/\/[^\s]+)/
    );
    if (prevRouteUrlMatch) {
      card.fromPrevRouteUrl = prevRouteUrlMatch[1];
    }

    const waitMatch = body.match(/평균 예상 대기시간.*?:\s*약\s*([0-9]+)분/);
    if (waitMatch) {
      card.waitMinutes = Number(waitMatch[1]);
    }

    const arrivalMatch = body.match(/예상 도착 시각:\s*([0-9:]+)/);
    if (arrivalMatch) {
      card.arrivalTime = arrivalMatch[1];
    }

    const openWaitMatch = body.match(/오픈까지 대기:\s*약\s*([0-9]+)분/);
    if (openWaitMatch) {
      card.openWaitMinutes = Number(openWaitMatch[1]);
    }

    const stayMatch = body.match(/매장 내 머무는 시간.*?:\s*약\s*([0-9]+)분/);
    if (stayMatch) {
      card.stayMinutes = Number(stayMatch[1]);
    }

    const nextDepartureMatch = body.match(/다음 매장 이동 시작 시각:\s*([0-9:]+)/);
    if (nextDepartureMatch) {
      card.nextDepartureTime = nextDepartureMatch[1];
    }

    const keywordsMatch = body.match(/대표 메뉴\/키워드:\s*([^\n]+)/);
    if (keywordsMatch) {
      card.keywords = keywordsMatch[1]
        .split(",")
        .map((v) => v.trim())
        .filter(Boolean);
    }

    const commentMatch = body.match(/👨‍🍳 전문가 코멘트:\s*([\s\S]*?)(?=\n=|$)/);
    if (commentMatch) {
      card.comment = commentMatch[1].trim();
    }

    return card;
  });

  return result;
}