import { createBrowserRouter, Navigate, useLocation } from "react-router";
import { ApiError } from "./api";
import { Shell } from "./components/Shell";
import { Skeleton } from "./components/ui";
import { useMe } from "./hooks";
import { ChallanPage, Challans } from "./pages/Challans";
import { GiveGold } from "./pages/GiveGold";
import { Home } from "./pages/Home";
import { KarigarPage, Karigars, NewKarigar } from "./pages/Karigars";
import { Login } from "./pages/Login";
import { More, NotFound, Shop } from "./pages/Shop";
import { OrderPage } from "./pages/Order";
import { Orders } from "./pages/Orders";
import { Phone } from "./pages/Phone";
import { TakeBack } from "./pages/TakeBack";

function RequireLogin() {
  const me = useMe();
  const location = useLocation();
  if (me.error instanceof ApiError && me.error.status === 401) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (!me.data) {
    return (
      <div className="mx-auto max-w-5xl p-6">
        {me.error ? <p className="text-vermilion">{me.error.message}</p> : <Skeleton />}
      </div>
    );
  }
  return <Shell me={me.data} />;
}

export const router = createBrowserRouter([
  { path: "/login", element: <Login /> },
  {
    element: <RequireLogin />,
    children: [
      { index: true, element: <Home /> },
      { path: "orders", element: <Orders /> },
      { path: "orders/:id", element: <OrderPage /> },
      { path: "give", element: <GiveGold /> },
      { path: "take-back", element: <TakeBack /> },
      { path: "karigars", element: <Karigars /> },
      { path: "karigars/new", element: <NewKarigar /> },
      { path: "karigars/:id", element: <KarigarPage /> },
      { path: "phone", element: <Phone /> },
      { path: "phone/:id", element: <Phone /> },
      { path: "challans", element: <Challans /> },
      { path: "challans/:id", element: <ChallanPage /> },
      { path: "shop", element: <Shop /> },
      { path: "more", element: <More /> },
      { path: "*", element: <NotFound /> },
    ],
  },
]);
