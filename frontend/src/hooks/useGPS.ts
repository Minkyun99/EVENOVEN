import { useEffect } from "react";
import { useLocationStore } from "../store/Location";

/**
 * 앱 전역에서 GPS를 추적하는 훅.
 * 이 훅을 한 곳(예: App.tsx 또는 최상위 레이아웃)에서만 마운트하세요.
 * 좌표는 useLocationStore().coords 로 어디서든 읽을 수 있습니다.
 */
export function useGPS() {
    const setCoords = useLocationStore((s) => s.setCoords);
    const setError = useLocationStore((s) => s.setError);
    const setWatchId = useLocationStore((s) => s.setWatchId);
    const watchId = useLocationStore((s) => s.watchId);

    useEffect(() => {
        if (!navigator.geolocation) {
            setError("이 브라우저는 GPS를 지원하지 않습니다.");
            return;
        }

        // 이미 추적 중이면 중복 등록 방지
        if (watchId !== null) return;

        const id = navigator.geolocation.watchPosition(
            (pos) => {
                setCoords({
                    latitude: pos.coords.latitude,
                    longitude: pos.coords.longitude,
                });
            },
            (err) => {
                console.warn("GPS 오류:", err.message);
                setError(err.message);
            },
            { enableHighAccuracy: true }
        );

        setWatchId(id);

        return () => {
            navigator.geolocation.clearWatch(id);
            setWatchId(null);
        };
    }, []);
}
