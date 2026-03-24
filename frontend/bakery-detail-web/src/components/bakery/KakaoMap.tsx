"use client";

import { useEffect, useRef, useState } from "react";
import { BakeryDetail, KakaoMapProps } from "@/types/bakery";

declare global {
  interface Window {
    kakao: any;
  }
}

export default function KakaoMap({
  bakeries,
  className = "w-full h-full",
  onMarkerClick,
  showRoute,
}: KakaoMapProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<any>(null);
  const markersRef = useRef<any[]>([]);
  const polylineRef = useRef<any>(null);
  const userMarkerRef = useRef<any>(null);
  const observerRef = useRef<ResizeObserver | null>(null);

  // 1. 지도 초기화 useEffect
  useEffect(() => {
    if (!window.kakao || !containerRef.current || map) return;

    const initializeMap = () => {
      window.kakao.maps.load(() => {
        if (!containerRef.current || map) return;

        // 좌표 설정 (데이터가 있으면 첫 번째 빵집, 없으면 대전 시청 기준)
        const lat = parseFloat(bakeries[0]?.latitude?.toString() || "36.3504");
        const lng = parseFloat(bakeries[0]?.longitude?.toString() || "127.3845");
        const center = new window.kakao.maps.LatLng(lat, lng);

        const options = {
          center: center,
          level: 3,
        };

        const newMap = new window.kakao.maps.Map(containerRef.current, options);
        
        // [중요] 레이아웃 재계산: 높이가 0으로 잡히는 현상 방지
        setTimeout(() => {
          newMap.relayout();
          newMap.setCenter(center);
        }, 100);

        setMap(newMap);

        // 부모 컨테이너 크기 변화 감지
        if (observerRef.current) observerRef.current.disconnect();
        observerRef.current = new ResizeObserver(() => {
          newMap.relayout();
        });
        observerRef.current.observe(containerRef.current!);
      });
    };

    if (window.kakao && window.kakao.maps) {
      initializeMap();
    } else {
      const script = document.querySelector('script[src*="dapi.kakao.com"]');
      if (script) {
        script.addEventListener("load", initializeMap);
      }
    }
  }, [bakeries]);

  // 2. 마커 및 경로 업데이트 useEffect
  useEffect(() => {
    if (!map || !bakeries || bakeries.length === 0) return;

    markersRef.current.forEach(m => m.setMap(null));
    markersRef.current = [];
    if (polylineRef.current) {
      polylineRef.current.setMap(null);
      polylineRef.current = null;
    }

    const bounds = new window.kakao.maps.LatLngBounds();
    const path: any[] = [];

    bakeries.forEach((bakery: BakeryDetail) => {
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

    if (bakeries.length > 1) {
      map.setBounds(bounds);
    } else if (bakeries.length === 1) {
      map.setCenter(path[0]);
    }
    
    map.relayout();
  }, [map, bakeries, showRoute, onMarkerClick]);

  // 3. GPS 및 핸들러 로직 (생략 없이 유지)
  useEffect(() => {
    if (typeof window === "undefined" || !navigator.geolocation || !map) return;
    const watchId = navigator.geolocation.watchPosition(
      (pos) => {
        const latlng = new window.kakao.maps.LatLng(pos.coords.latitude, pos.coords.longitude);
        if (!userMarkerRef.current) {
          userMarkerRef.current = new window.kakao.maps.Marker({ position: latlng, map: map, zIndex: 10 });
        } else {
          userMarkerRef.current.setPosition(latlng);
        }
      },
      null,
      { enableHighAccuracy: true }
    );
    return () => navigator.geolocation.clearWatch(watchId);
  }, [map]);

  const handleCenterOnMe = () => {
    if (userMarkerRef.current) map.panTo(userMarkerRef.current.getPosition());
  };

  const handleCenterOnBakeries = () => {
    if (!map || bakeries.length === 0) return;
    const bounds = new window.kakao.maps.LatLngBounds();
    bakeries.forEach(b => {
      if (b.latitude && b.longitude) {
        bounds.extend(new window.kakao.maps.LatLng(parseFloat(b.latitude.toString()), parseFloat(b.longitude.toString())));
      }
    });
    map.setBounds(bounds);
  };

  return (
    <div className={`relative w-full h-full ${className}`}>
      {/* 핵심 수정 부분: style로 최소 높이를 강제합니다 */}
      <div 
        ref={containerRef} 
        className="w-full h-full" 
        style={{ minHeight: '360px', height: '100%' }} 
      />
      
      <div className="absolute right-4 top-4 z-30 flex flex-col gap-2">
        <button onClick={handleCenterOnMe} className="w-11 h-11 bg-white rounded-xl shadow-md border border-primary/10 flex items-center justify-center text-primary">
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
            <path d="M12 8C9.79086 8 8 9.79086 8 12C8 14.2091 9.79086 16 12 16C14.2091 16 16 14.2091 16 12C16 9.79086 14.2091 8 12 8Z" fill="currentColor"/>
            <path fillRule="evenodd" clipRule="evenodd" d="M12 2C6.47715 2 2 6.47715 2 12C2 17.5228 6.47715 22 12 22C17.5228 22 22 17.5228 22 12C22 6.47715 17.5228 2 12 2ZM4 12C4 7.58172 7.58172 4 12 4C16.4183 4 20 7.58172 20 12C20 16.4183 16.4183 20 12 20C7.58172 20 4 16.4183 4 12Z" fill="currentColor" fillOpacity="0.2"/>
            <path d="M12 4V2M12 22V20M20 12H22M2 12H4" stroke="currentColor" strokeWidth="2" strokeLinecap="round"/>
          </svg>
        </button>
        <button onClick={handleCenterOnBakeries} className="w-11 h-11 bg-white rounded-xl shadow-md border border-primary/10 flex items-center justify-center text-primary/60">
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
            <path d="M12 21.5C12 21.5 19 14.5 19 9.5C19 5.63401 15.866 2.5 12 2.5C8.13401 2.5 5 5.63401 5 9.5C5 14.5 12 21.5 12 21.5Z" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
            <circle cx="12" cy="9.5" r="2.5" stroke="currentColor" strokeWidth="2"/>
          </svg>
        </button>
      </div>
    </div>
  );
}