"use client";

import { createContext, useContext } from "react";
import type { Me } from "./api";

/** The signed-in operator. Provided by app/app/layout.tsx after GET /v1/auth/me succeeds. */
export const SessionContext = createContext<Me | null>(null);

/** Current operator. Throws when used outside the /app layout (there is no session there). */
export function useSession(): Me {
  const me = useContext(SessionContext);
  if (!me) throw new Error("no session");
  return me;
}
