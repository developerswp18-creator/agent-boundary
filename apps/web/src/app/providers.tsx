"use client";

import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { ApiError } from "@/lib/api";
import { shouldRetry } from "@/lib/errors";

/** A 401 anywhere means the session ended: go to sign-in once, with a reason. */
function onSessionError(error: unknown): void {
  if (error instanceof ApiError && error.status === 401 && typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
    window.location.assign("/login?expired=1");
  }
}

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        queryCache: new QueryCache({ onError: onSessionError }),
        mutationCache: new MutationCache({ onError: onSessionError }),
        defaultOptions: { queries: { retry: shouldRetry, refetchOnWindowFocus: false, staleTime: 2000 } },
      }),
  );
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
