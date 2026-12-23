"use client";
import { useEffect, useSyncExternalStore } from "react";

/** The dashboard's pages. The server knows the same list, in app.py, so that opening or reloading one works. */
export const PAGES: Record<string, string> = { "": "Integrations", messages: "Messages", policies: "Policies", connections: "Connections", memory: "Memory", usage: "Usage", guide: "How to use", account: "Account" };

const subscribe = (fn: () => void) => {
  addEventListener("popstate", fn);
  addEventListener("routed", fn);
  return () => { removeEventListener("popstate", fn); removeEventListener("routed", fn); };
};

export function go(path: string, replace = false) {
  if (path !== location.pathname + location.search) history[replace ? "replaceState" : "pushState"](null, "", path);
  dispatchEvent(new Event("routed"));
  scrollTo(0, 0);
}

/** The current page and id, from /app/PAGE/ID or /admin/PAGE. Links within the same portal change the address without a reload. */
export function useRoute(base: "/app" | "/admin" = "/app"): [string, string] {
  const path = useSyncExternalStore(subscribe, () => location.pathname, () => `${base}/`);
  useEffect(() => {
    // Links from before pages had their own addresses, such as /app/#run/abc.
    const [page, id] = base === "/app" ? location.hash.slice(1).split("/") : [];
    if (page === "run" && id) go(`/app/integrations/${id}`, true);
    else if (page && page in PAGES) go(`/app/${page}`, true);
    const click = (e: MouseEvent) => {
      const a = (e.target as Element).closest?.("a");
      if (!a || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || a.target || a.origin !== location.origin || !`${a.pathname}/`.startsWith(`${base}/`)) return;
      e.preventDefault();
      go(a.pathname + a.search);
    };
    document.addEventListener("click", click);
    return () => document.removeEventListener("click", click);
  }, [base]);
  const [page = "", id = ""] = path.slice(base.length).replace(/^\//, "").split("/");
  return [page, id];
}
