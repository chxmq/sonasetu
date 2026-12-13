import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "react-router";
import { ApiError } from "./api";
import { router } from "./App";
import "./index.css";

export const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 10_000, retry: (count, e) => !(e instanceof ApiError && e.status < 500) && count < 2 } },
  // A session that ended mid-use (logged out on another device): re-check who is logged in, which sends them to login.
  queryCache: new QueryCache({
    onError: (e, query) => {
      if (e instanceof ApiError && e.status === 401 && query.queryKey[0] !== "me") queryClient.invalidateQueries({ queryKey: ["me"] });
    },
  }),
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);
