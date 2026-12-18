import { toast } from "sonner";
import { ApiError } from "../client";

/** The text to show: ApiError and NetworkError messages are already safe for users. */
export function errorMessage(error: unknown, fallback = "Something went wrong."): string {
  return error instanceof Error && error.message ? error.message : fallback;
}

/** Shows one toast per distinct message. A 401 is skipped: client.ts already signals "session lost" and the guard redirects. */
export function toastError(error: unknown, fallback?: string): void {
  if (error instanceof ApiError && error.status === 401) return;
  const message = errorMessage(error, fallback);
  toast.error(message, { id: message });
}
