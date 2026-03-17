import { create } from "zustand";


export interface Bakery {
  id: number;
  name: string;
  address: string;
  specialty: string;
  rating: number;
  tags: string[];
}


