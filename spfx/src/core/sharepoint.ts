/**
 * The SharePoint REST API of the BAIO site, over SPFx's SPHttpClient (the user's own Entra
 * session: no tokens to handle here). Everything else talks to SharePoint through this.
 *
 *   const sp = new SpRest(context.spHttpClient, SPHttpClient.configurations.v1, "https://banco.sharepoint.com/sites/baio");
 *   const items = await sp.get<{ value: Item[] }>(`${sp.list("BaioChats")}/items?$top=50`);
 *
 * JSON in and out with odata=nometadata: plain objects, no __metadata.
 */

import type { SPHttpClientResponse } from "@microsoft/sp-http";

import { AppError } from "./errors";

const JSON_HEADERS = {
  Accept: "application/json;odata=nometadata",
  "Content-Type": "application/json;odata=nometadata",
};

/** The part of SPHttpClient this module uses: a fake in tests. */
export interface SpHttp {
  get(url: string, config: unknown, options?: RequestInit): Promise<SPHttpClientResponse>;
  post(url: string, config: unknown, options: RequestInit): Promise<SPHttpClientResponse>;
}

export class SpRest {
  /** `config` is SPHttpClient.configurations.v1 (given, so this module runs outside SPFx: tests). */
  constructor(
    private readonly http: SpHttp,
    private readonly config: unknown,
    readonly siteUrl: string,
  ) {}

  /** The REST address of a list of this site, by title. */
  list(title: string): string {
    return `${this.siteUrl}/_api/web/lists/getbytitle('${title.replace(/'/g, "''")}')`;
  }

  async get<T>(url: string): Promise<T> {
    const res = await this.http.get(this.absolute(url), this.config, {
      headers: JSON_HEADERS,
    });
    return this.read<T>(res, url);
  }

  async post<T>(url: string, body: unknown): Promise<T> {
    const res = await this.http.post(this.absolute(url), this.config, {
      headers: JSON_HEADERS,
      body: JSON.stringify(body),
    });
    return this.read<T>(res, url);
  }

  /** Change some fields of an item (MERGE: the others stay). */
  async merge(url: string, body: unknown): Promise<void> {
    const res = await this.http.post(this.absolute(url), this.config, {
      headers: { ...JSON_HEADERS, "IF-MATCH": "*", "X-HTTP-Method": "MERGE" },
      body: JSON.stringify(body),
    });
    await this.read<void>(res, url);
  }

  async remove(url: string): Promise<void> {
    const res = await this.http.post(this.absolute(url), this.config, {
      headers: { ...JSON_HEADERS, "IF-MATCH": "*", "X-HTTP-Method": "DELETE" },
    });
    await this.read<void>(res, url);
  }

  private absolute(url: string): string {
    return url.startsWith("http") ? url : `${this.siteUrl}${url}`;
  }

  private async read<T>(res: SPHttpClientResponse, url: string): Promise<T> {
    if (!res.ok) throw new AppError(res.status, await errorText(res, url));
    if (res.status === 204) return undefined as T;
    const text = await res.text();
    return (text ? JSON.parse(text) : undefined) as T;
  }
}

/** SharePoint's own message ({"odata.error": {"message": {"value"}}}), or the status. */
async function errorText(res: SPHttpClientResponse, url: string): Promise<string> {
  try {
    const body = (await res.json()) as { "odata.error"?: { message?: { value?: string } } };
    const message = body["odata.error"]?.message?.value;
    if (message) return message;
  } catch {
    /* not JSON */
  }
  return `o SharePoint respondeu ${res.status} a ${url.split("?")[0]}`;
}
