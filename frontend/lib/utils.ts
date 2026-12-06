import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

// Only http(s) links, or the app's own click-time checkout redirect, may become an href: a
// hostile data source could otherwise smuggle a `javascript:` URL. First valid url, or undefined.
export function safeHref(...urls: (string | null | undefined)[]): string | undefined {
  for (const url of urls) {
    if (url && (/^https?:\/\//i.test(url) || url.startsWith("/api/go/"))) return url;
  }
  return undefined;
}
