/**
 * The errors the services raise, with an HTTP-like status so the screens can tell "not found"
 * (404: back to the start) from the rest. The backend's core/exceptions, in one class.
 */

import { noteError } from "./last-error";

export class AppError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "AppError";
    noteError(`${status} ${message}`); // Definições → "Copiar último erro"
  }
}

export const notFound = (what: string): AppError => new AppError(404, `${what} não encontrado`);
export const badRequest = (why: string): AppError => new AppError(400, why);
export const conflict = (why: string): AppError => new AppError(409, why);
export const notConfigured = (why: string): AppError => new AppError(501, why);
export const forbidden = (why: string): AppError => new AppError(403, why);

/** Any error as the one line the user reads. */
export function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
