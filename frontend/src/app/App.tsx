import { createBrowserRouter, RouterProvider, Navigate } from "react-router";
import MainPage from "./pages/MainPage";
import ChatPage from "./pages/ChatPage";
import SearchPage from "./pages/SearchPage";
import ProfilePage from "./pages/ProfilePage";
import MyMapPage from "./pages/MyMapPage";
import SharePage from "./pages/SharePage";
import KeywordSelectionPage from "./pages/KeywordSelectionPage";
import LoginPage from "./pages/LoginPage";
import KakaoCallback from "./pages/KakaoCallback";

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
