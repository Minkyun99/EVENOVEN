import { create } from "zustand";

export type Coords = {
    latitude: number;
    longitude: number;
};

type LocationState = {
    /** 현재 유저 GPS 좌표 (null = 아직 수신 안됨 또는 권한 거부) */
    coords: Coords | null;
    /** GPS 추적 오류 메시지 */
    error: string | null;
    /** watchPosition ID (중복 등록 방지) */
    watchId: number | null;

    setCoords: (coords: Coords) => void;
    setError: (msg: string) => void;
    setWatchId: (id: number | null) => void;
    clearLocation: () => void;
};

export const useLocationStore = create<LocationState>((set) => ({
    coords: null,
    error: null,
    watchId: null,

    setCoords: (coords) => set({ coords, error: null }),
    setError: (error) => set({ error }),
    setWatchId: (watchId) => set({ watchId }),
    clearLocation: () => set({ coords: null, error: null, watchId: null }),
}));
