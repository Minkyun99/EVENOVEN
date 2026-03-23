import { useEffect, useRef, useState } from "react";
import { Bakery, KakaoMapProps } from "../types/Bakery";

// window.kakao 타입을 인식하게 함
declare global {
    interface Window {
        kakao: any;
    }
}

export default function KakaoMap({ bakeries, className = "w-full h-full", onMarkerClick, showRoute, hideControls }: KakaoMapProps) {
    const containerRef = useRef<HTMLDivElement>(null);
    const [map, setMap] = useState<any>(null);
    const markersRef = useRef<any[]>([]);
    const polylineRef = useRef<any>(null);
    const userMarkerRef = useRef<any>(null);
    const observerRef = useRef<ResizeObserver | null>(null);

    // 1. 지도 초기화
    useEffect(() => {
        if (!window.kakao || !containerRef.current || map) return;

        const initialize = (currBakeries: Bakery[]) => {
            window.kakao.maps.load(() => {
                if (!containerRef.current || map) return;

                try {
                    const firstBakery = currBakeries && currBakeries.length > 0 ? currBakeries[0] : null;
                    const center = new window.kakao.maps.LatLng(
                        parseFloat(firstBakery?.latitude?.toString() || "37.5665"),
                        parseFloat(firstBakery?.longitude?.toString() || "126.9780")
                    );
                    
                    const options = {
                        center: center,
                        level: 3,
                    };

                    const newMap = new window.kakao.maps.Map(containerRef.current, options);
                    setMap(newMap);

                    // ResizeObserver 설정
                    if (observerRef.current) observerRef.current.disconnect();
                    observerRef.current = new ResizeObserver(() => {
                        newMap.relayout();
                        // 사이즈가 0에서 정상으로 돌아올 때 중심 다시 잡기
                        if (containerRef.current?.offsetHeight && containerRef.current.offsetHeight > 0) {
                             newMap.setCenter(center);
                        }
                    });
                    observerRef.current.observe(containerRef.current!);

                    setTimeout(() => newMap.relayout(), 100);
                } catch (e) {
                    console.error("KakaoMap: Error in Map creation", e);
                }
            });
        };

        if (window.kakao && !window.kakao.maps) {
            const interval = setInterval(() => {
                if (window.kakao && window.kakao.maps) {
                    clearInterval(interval);
                    initialize(bakeries);
                }
            }, 100);
            return () => clearInterval(interval);
        } else if (window.kakao && window.kakao.maps) {
            initialize(bakeries);
        }
    }, [bakeries, map]);

    // Cleanup for observer
    useEffect(() => {
        return () => {
            if (observerRef.current) {
                observerRef.current.disconnect();
            }
        };
    }, []);

    // 2. 빵집 마커 및 경로 업데이트
    useEffect(() => {
        if (!map || !bakeries || bakeries.length === 0) return;

        // 기존 마커 및 선 제거
        markersRef.current.forEach(m => m.setMap(null));
        markersRef.current = [];
        if (polylineRef.current) {
            polylineRef.current.setMap(null);
            polylineRef.current = null;
        }

        const bounds = new window.kakao.maps.LatLngBounds();
        const path: any[] = [];

        bakeries.forEach((bakery: Bakery) => {
            if (!bakery.latitude || !bakery.longitude) return;

            const position = new window.kakao.maps.LatLng(
                parseFloat(bakery.latitude.toString()),
                parseFloat(bakery.longitude.toString())
            );

            const marker = new window.kakao.maps.Marker({
                position: position,
                map: map,
            });

            if (onMarkerClick) {
                window.kakao.maps.event.addListener(marker, "click", () => {
                    onMarkerClick(bakery);
                });
            }

            markersRef.current.push(marker);
            bounds.extend(position);
            path.push(position);
        });

        // 경로 선
        if (showRoute && path.length > 1) {
            const polyline = new window.kakao.maps.Polyline({
                path: path,
                strokeWeight: 5,
                strokeColor: "#FF6B6B",
                strokeOpacity: 0.8,
                strokeStyle: "solid",
            });
            polyline.setMap(map);
            polylineRef.current = polyline;
        }

        // 범위 조정
        if (bakeries.length > 1) {
            map.setBounds(bounds);
        } else if (bakeries.length === 1) {
            const pos = new window.kakao.maps.LatLng(
                parseFloat(bakeries[0].latitude!.toString()),
                parseFloat(bakeries[0].longitude!.toString())
            );
            map.setCenter(pos);
        }

        setTimeout(() => map.relayout(), 100);
    }, [map, bakeries, showRoute, onMarkerClick]);

    // 3. 실시간 GPS 연동
    useEffect(() => {
        if (!navigator.geolocation || !map) return;

        const watchId = navigator.geolocation.watchPosition(
            (pos) => {
                const { latitude, longitude } = pos.coords;
                const latlng = new window.kakao.maps.LatLng(latitude, longitude);

                if (!userMarkerRef.current) {
                    userMarkerRef.current = new window.kakao.maps.Marker({
                        position: latlng,
                        map: map,
                        zIndex: 10
                    });
                } else {
                    userMarkerRef.current.setPosition(latlng);
                }
            },
            (err) => {
                console.warn("GPS Permission or Error:", err);
            },
            { enableHighAccuracy: true }
        );

        return () => navigator.geolocation.clearWatch(watchId);
    }, [map]);

    const handleCenterOnMe = () => {
        if (!navigator.geolocation) {
          alert("GPS를 지원하지 않는 브라우저입니다.");
          return;
        }

        if (userMarkerRef.current) {
            map.panTo(userMarkerRef.current.getPosition());
        } else {
            navigator.geolocation.getCurrentPosition(
                (pos) => {
                    const latlng = new window.kakao.maps.LatLng(pos.coords.latitude, pos.coords.longitude);
                    map.panTo(latlng);
                },
                (err) => alert("위치 정보를 가져올 수 없습니다. GPS 권한을 확인해주세요."),
                { enableHighAccuracy: true }
            );
        }
    };

    const handleCenterOnBakeries = () => {
        if (!map || !bakeries || bakeries.length === 0) return;
        const bounds = new window.kakao.maps.LatLngBounds();
        bakeries.forEach((b: Bakery) => {
            if (b.latitude && b.longitude) {
                bounds.extend(new window.kakao.maps.LatLng(parseFloat(b.latitude.toString()), parseFloat(b.longitude.toString())));
            }
        });
        map.setBounds(bounds);
    };

    return (
        <div className={className}>
            <div ref={containerRef} className="w-full h-full" />
            
            {!hideControls && (
                <div className="absolute right-4 top-4 z-30 flex flex-col gap-2">
                    {/* GPS 버튼 */}
                    <button
                        onClick={handleCenterOnMe}
                        className="w-11 h-11 bg-white rounded-xl shadow-md border border-primary/10 flex items-center justify-center text-primary hover:bg-primary/5 transition-all active:scale-95"
                        title="내 위치 찾기"
                    >
                        <svg width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                            <path d="M12 8C9.79086 8 8 9.79086 8 12C8 14.2091 9.79086 16 12 16C14.2091 16 16 14.2091 16 12C16 9.79086 14.2091 8 12 8Z" fill="currentColor"/>
                            <path fillRule="evenodd" clipRule="evenodd" d="M12 2C6.47715 2 2 6.47715 2 12C2 17.5228 6.47715 22 12 22C17.5228 22 22 17.5228 22 12C22 6.47715 17.5228 2 12 2ZM4 12C4 7.58172 7.58172 4 12 4C16.4183 4 20 7.58172 20 12C20 16.4183 16.4183 20 12 20C7.58172 20 4 16.4183 4 12Z" fill="currentColor" fillOpacity="0.2"/>
                            <path d="M12 4V2M12 22V20M20 12H22M2 12H4" stroke="currentColor" strokeWidth="2" strokeLinecap="round"/>
                        </svg>
                    </button>

                    {/* 핀 위치로 돌아가기 버튼 */}
                    <button
                        onClick={handleCenterOnBakeries}
                        className="w-11 h-11 bg-white rounded-xl shadow-md border border-primary/10 flex items-center justify-center text-primary/60 hover:text-primary hover:bg-primary/5 transition-all active:scale-95"
                        title="빵집 위치로"
                    >
                        <svg width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                            <path d="M12 21.5C12 21.5 19 14.5 19 9.5C19 5.63401 15.866 2.5 12 2.5C8.13401 2.5 5 5.63401 5 9.5C5 14.5 12 21.5 12 21.5Z" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
                            <circle cx="12" cy="9.5" r="2.5" stroke="currentColor" strokeWidth="2"/>
                        </svg>
                    </button>
                </div>
            )}
        </div>
    );
}
