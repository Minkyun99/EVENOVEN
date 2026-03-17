// src/types/Bakery.ts
export interface Review {
  id: number;
  username: string;
  rating: number;
  comment: string;
  date: string;
  images?: string[];
}

export interface Bakery {
  id: number;
  name: string;
  address: string;
  specialty: string;
  rating: number;
  tags?: string[];
}

export interface BakeryDetail extends Bakery {
  slug: string;
  description?: string;
  hours?: string;
  phone?: string;
  waitingTime?: Record<string, string>;
  images?: string[];
  reviews?: Review[];
  latitude?: number;
  longitude?: number;
}

export interface BakeryDetailModalProps {
  isOpen: boolean;
  onClose: () => void;
  bakery: BakeryDetail | null;
}