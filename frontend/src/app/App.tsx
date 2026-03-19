import { createBrowserRouter, RouterProvider, Navigate } from "react-router";
import MainPage from "./pages/MainPage";
import ChatPage from "./pages/ChatPage";
import SearchPage from "./pages/SearchPage";
import ProfilePage from "./pages/ProfilePage";
import MyMapPage from "./pages/MyMapPage";
import SharePage from "./pages/SharePage";
import LoginPage from "./pages/LoginPage";
import KakaoCallback from "./pages/KakaoCallback";
import ReviewWritePage from "./pages/ReviewWritePage";
import ReviewEditPage from "./pages/ReviewEditPage";


const router = createBrowserRouter([
  {
    path: "/",
    element: <MainPage />,
  },
  {
    path: "/chat",
    element: <ChatPage />,
  },
  {
    path: "/search",
    element: <SearchPage />,
  },
  {
    path: "/profile",
    element: <ProfilePage />,
  },
  {
    path: "/map",
    element: <MyMapPage />,
  },
  {
    path: "/share",
    element: <SharePage />,
  },
  {
    path: "/auth/kakao/callback",
    element: <KakaoCallback />,
  },
  {
    path: "/login",
    element: <LoginPage />,
  },
  {
    path: "*",
    element: <Navigate to="/" replace />,
  },
  {
    path: "/Review/Write",
    element: <ReviewWritePage />
  },
  {
   path: "/review/edit",
   element: <ReviewEditPage />
  },
]);

import { useEffect } from "react";
import { useUserStore } from "../store/User";

export default function App() {
  const syncAuth = useUserStore((state) => state.syncAuth);

  useEffect(() => {
    syncAuth();
  }, [syncAuth]);

  return <RouterProvider router={router} />;
}
