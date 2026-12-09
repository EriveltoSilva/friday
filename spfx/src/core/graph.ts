/**
 * Microsoft Graph with the user's own Entra session: SharePoint gives the web part a token for
 * Graph (aadTokenProviderFactory), with the permissions an administrator approved for the
 * tenant's SPFx solutions (package-solution.json: webApiPermissionRequests). No OAuth of our own.
 *
 *   const me = await graph.get<{ displayName: string }>("/me");
 *
 * Times are asked in UTC (the Prefer header) and shown in the browser's local time.
 */

import { AppError } from "./errors";

const BASE = "https://graph.microsoft.com/v1.0";
const PREFER = 'outlook.timezone="UTC", outlook.body-content-type="text"';

export interface Graph {
  get<T>(path: string): Promise<T>;
  post<T>(path: string, body: unknown): Promise<T>;
  patch<T>(path: string, body: unknown): Promise<T>;
}

/** What a refusal from Graph means for the user. */
export function graphError(status: number, detail: string): AppError {
  if (status === 401 || status === 403) {
    return new AppError(
      403,
      "O BAIO ainda não tem acesso ao teu Microsoft 365: um administrador tem de aprovar as permissões do Microsoft Graph (centro de administração do SharePoint → Acesso à API).",
    );
  }
  if (status === 404) return new AppError(404, "não encontrei esse item no teu Microsoft 365");
  if (status === 429) return new AppError(429, "o Microsoft 365 pediu para esperar um pouco: tenta daqui a um minuto");
  return new AppError(502, `o Microsoft 365 não respondeu (${status}${detail ? `: ${detail}` : ""})`);
}

export class GraphRest implements Graph {
  private readonly token: () => Promise<string>;
  private readonly fetchFn: typeof fetch;

  constructor(token: () => Promise<string>, fetchFn: typeof fetch) {
    this.token = token;
    this.fetchFn = fetchFn;
  }

  get<T>(path: string): Promise<T> {
    return this.send<T>("GET", path);
  }

  post<T>(path: string, body: unknown): Promise<T> {
    return this.send<T>("POST", path, body);
  }

  patch<T>(path: string, body: unknown): Promise<T> {
    return this.send<T>("PATCH", path, body);
  }

  private async send<T>(method: string, path: string, body?: unknown): Promise<T> {
    let token: string;
    try {
      token = await this.token();
    } catch {
      throw graphError(403, "");
    }
    const res = await this.fetchFn(path.startsWith("https://") ? path : BASE + path, {
      method,
      headers: {
        Authorization: `Bearer ${token}`,
        Prefer: PREFER,
        ...(body === undefined ? {} : { "Content-Type": "application/json" }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!res.ok) {
      const detail = await res
        .json()
        .then((j: { error?: { message?: string } }) => j.error?.message ?? "")
        .catch(() => "");
      throw graphError(res.status, String(detail).slice(0, 200));
    }
    if (res.status === 202 || res.status === 204) return {} as T;
    return (await res.json()) as T;
  }
}
