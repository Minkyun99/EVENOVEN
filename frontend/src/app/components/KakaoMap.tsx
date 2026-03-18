import { useEffect, useRef } from "react";

/**
 * 빵집(Bakery) 데이터 인터페이스
 * 프로젝트 전반에서 사용되는 위도(lat), 경도(lng) 정보를 포함합니다.
 */
interface Bakery {
    id: number;
    name: string;
    lat: number;
    lng: number;
    [key: string]: any;
}

interface KakaoMapProps {
    bakeries: Bakery[];      // 지도에 표시할 빵집 리스트
    className?: string;      // 컨테이너 스타일링 (Tailwind 등)
    onMarkerClick?: (bakery: Bakery) => void; // 마커 클릭 시 콜백
}

// window.kakao 타입을 인식하게 함 (src/types/kakao.d.ts에 정의해도 좋습니다)
declare global {
    interface Window {
        kakao: any;
    }
}

export default function KakaoMap({ bakeries, className = "w-full h-full", onMarkerClick }: KakaoMapProps) {
    const containerRef = useRef<HTMLDivElement>(null);
    const mapInstance = useRef<any>(null);

    useEffect(() => {
        // 1. 카카오 지도 객체가 있고, 컨테이너가 준비되었으며, 뿌려줄 데이터가 있을 때 실행
        if (!window.kakao || !containerRef.current || !bakeries || bakeries.length === 0) {
            console.log("KakaoMap: Missing prerequisites", { kakao: !!window.kakao, container: !!containerRef.current, bakeries: bakeries?.length });
            return;
        }

        // 2. autoload=false 설정으로 인해 kakao.maps.load() 내부에서 초기화 진행
        window.kakao.maps.load(() => {
            if (!containerRef.current) return;

            try {
                // 이미 생성된 지도 인스턴스가 없다면 새로 생성
                const firstBakery = bakeries[0];
                const center = new window.kakao.maps.LatLng(firstBakery.lat, firstBakery.lng);
                const options = {
                    center: center,
                    level: 3,
                };

                const map = new window.kakao.maps.Map(containerRef.current, options);
                mapInstance.current = map;

                const bounds = new window.kakao.maps.LatLngBounds();

                // 3. 빵집 리스트 순회하며 마커 생성
                bakeries.forEach((bakery) => {
                    if (!bakery.lat || !bakery.lng) {
                        return;
                    }
                    const position = new window.kakao.maps.LatLng(bakery.lat, bakery.lng);
                    const marker = new window.kakao.maps.Marker({
                        position: position,
                        map: map,
                    });

                    // 4. 모든 마커가 보이도록 범위(Bounds) 확장
                    bounds.extend(position);

                    // 마커 클릭 이벤트
                    if (onMarkerClick) {
                        window.kakao.maps.event.addListener(marker, "click", () => {
                            onMarkerClick(bakery);
                        });
                    }
                });

                // 5. 모든 핀이 화면에 들어오도록 지도의 중심/확대레벨 자동 조절
                if (bakeries.length > 1) {
                    map.setBounds(bounds);
                } else if (bakeries.length === 1) {
                    map.setCenter(new window.kakao.maps.LatLng(bakeries[0].lat, bakeries[0].lng));
                }

                // 6. 레이아웃 리프레시 (지도가 깨지는 현상 방지)
                // 모달/애니메이션 대응을 위해 여러 번 호출
                [100, 300, 500].forEach(delay => {
                    setTimeout(() => {
                        if (mapInstance.current) {
                            mapInstance.current.relayout();
                            if (bakeries.length > 1) {
                                mapInstance.current.setBounds(bounds);
                            }
                        }
                    }, delay);
                });
            } catch (error) {
                console.error("KakaoMap: Error initializing map", error);
            }
        });
    }, [bakeries]); // 데이터가 바뀔 때마다 다시 그림

    return (
        <div
            ref={containerRef}
            className={className}
        />
    );
}
