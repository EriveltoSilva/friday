/**
 * A SharePoint site in memory, for tests: the REST calls core/ makes (lists, fields, items with
 * a simple $filter/$orderby/$top, the current user, storage entities). Each item gets an Id,
 * Created, Modified and the AuthorId of `userId`.
 *
 *   const site = new FakeSharePoint();
 *   const sp = new SpRest(site, {}, FakeSharePoint.URL);
 */

import type { SPHttpClientResponse } from "@microsoft/sp-http";

import type { SpHttp } from "../core/sharepoint";

type Item = Record<string, unknown> & { Id: number; Created: string; Modified: string; AuthorId: number };

interface FakeList {
  title: string;
  fields: Set<string>;
  items: Item[];
  versions: Map<number, Item[]>; // item id -> every state it had, oldest first
  nextId: number;
  props: Record<string, unknown>;
}

const LIST = /\/_api\/web\/lists\/getbytitle\('((?:[^']|'')+)'\)(.*)$/;

export class FakeSharePoint implements SpHttp {
  static readonly URL = "https://banco.sharepoint.com/sites/baio";
  readonly lists = new Map<string, FakeList>();
  readonly storage: Record<string, string> = {};
  userId = 7;
  userName = "Maria João Silva";
  /** Who the site knows (siteusers) and who are its owners (the administrators). */
  readonly people = new Map<number, { Title: string; Email: string; LoginName: string }>();
  readonly owners = new Set<number>([7]);
  canManage = true;
  private clock = Date.parse("2026-12-09T09:00:00Z");

  async get(url: string): Promise<SPHttpClientResponse> {
    return this.handle("GET", url);
  }

  async post(url: string, _config: unknown, options: RequestInit): Promise<SPHttpClientResponse> {
    const method = (options.headers as Record<string, string> | undefined)?.["X-HTTP-Method"] ?? "POST";
    const body = typeof options.body === "string" && options.body ? JSON.parse(options.body) : {};
    return this.handle(method, url, body);
  }

  /** The items of a list, as stored. */
  items(title: string): Item[] {
    return this.lists.get(title)?.items ?? [];
  }

  private now(): string {
    this.clock += 1000; // every write a second later: Modified orders are stable
    return new Date(this.clock).toISOString();
  }

  private handle(method: string, url: string, body?: Record<string, unknown>): SPHttpClientResponse {
    const path = decodeURIComponent(url.replace(FakeSharePoint.URL, ""));
    try {
      return reply(200, this.route(method, path, body ?? {}));
    } catch (e) {
      const status = (e as { status?: number }).status ?? 500;
      return reply(status, { "odata.error": { message: { value: (e as Error).message } } });
    }
  }

  private route(method: string, path: string, body: Record<string, unknown>): unknown {
    if (path.startsWith("/_api/web/currentuser")) {
      return { Id: this.userId, Title: this.userName, Email: "maria.silva@banco.ao", LoginName: "i:0#.f|membership|maria.silva@banco.ao" };
    }
    const people = this.peopleRoute(method, path, body);
    if (people !== undefined) return people;
    if (path.startsWith("/_api/web/effectiveBasePermissions")) return { High: "0", Low: this.canManage ? String(0x40000000) : "0" };
    const entity = /GetStorageEntity\('([^']+)'\)/.exec(path);
    if (entity) return { Value: this.storage[entity[1]] ?? null };
    if (path.startsWith("/_api/web/lists?")) return { value: Array.from(this.lists.values()).map((l) => ({ Title: l.title })) };
    if (path === "/_api/web/lists" && method === "POST") return this.createList(String(body.Title));
    const m = LIST.exec(path);
    if (!m) throw Object.assign(new Error(`rota desconhecida: ${method} ${path}`), { status: 404 });
    const list = this.lists.get(m[1].replace(/''/g, "'"));
    if (!list) throw Object.assign(new Error(`a lista ${m[1]} não existe`), { status: 404 });
    return this.listRoute(list, method, m[2], body);
  }

  private peopleRoute(method: string, path: string, body: Record<string, unknown>): unknown {
    const person = (id: number): Record<string, unknown> => ({ Id: id, ...(this.people.get(id) ?? { Title: this.userName, Email: "maria.silva@banco.ao", LoginName: "i:0#.f|membership|maria.silva@banco.ao" }) });
    if (path.startsWith("/_api/web/siteusers")) return { value: [this.userId, ...this.people.keys()].filter((v, i, a) => a.indexOf(v) === i).map(person) };
    if (!path.startsWith("/_api/web/associatedownergroup/users")) return undefined;
    if (!this.canManage && method !== "GET") throw Object.assign(new Error("Acesso negado."), { status: 403 });
    const removed = /removebyid\((\d+)\)/.exec(path);
    if (removed) {
      this.owners.delete(Number(removed[1]));
      return {};
    }
    if (method === "POST") {
      const found = [...this.people.entries()].find(([, p]) => p.LoginName === body.LoginName);
      if (found) this.owners.add(found[0]);
      return {};
    }
    return { value: [...this.owners].map(person) };
  }

  private createList(title: string): unknown {
    if (!this.canManage) throw Object.assign(new Error("Acesso negado."), { status: 403 });
    this.lists.set(title, { title, fields: new Set(["Title", "Author"]), items: [], nextId: 1, props: {}, versions: new Map() });
    return { Title: title };
  }

  private listRoute(list: FakeList, method: string, rest: string, body: Record<string, unknown>): unknown {
    if (rest === "" && method === "MERGE") return Object.assign(list.props, body) && undefined;
    if (rest.startsWith("?")) return { ...list.props };
    if (rest.startsWith("/fields/createfieldasxml")) {
      const xml = String((body.parameters as { SchemaXml: string }).SchemaXml);
      list.fields.add(/Name="([^"]+)"/.exec(xml)?.[1] ?? "");
      return {};
    }
    if (rest.startsWith("/fields/getbyinternalnameortitle")) return method === "GET" ? { Indexed: true } : undefined;
    if (rest.startsWith("/fields")) return { value: Array.from(list.fields).map((f) => ({ InternalName: f })) };
    const versions = /^\/items\((\d+)\)\/versions/.exec(rest);
    if (versions) return { value: (list.versions.get(Number(versions[1])) ?? []).map((v) => ({ ...v })).reverse() };
    const one = /^\/items\((\d+)\)$/.exec(rest);
    if (one) return this.itemRoute(list, Number(one[1]), method, body);
    if (rest.startsWith("/items") && method === "POST") return this.addItem(list, body);
    if (rest.startsWith("/items")) return { value: query(list.items, rest.split("?")[1] ?? "").map((i) => this.withAuthor(i)) };
    throw Object.assign(new Error(`rota de lista desconhecida: ${method} ${rest}`), { status: 404 });
  }

  private addItem(list: FakeList, body: Record<string, unknown>): Item {
    const at = this.now();
    const item: Item = { ...body, Id: list.nextId++, Created: at, Modified: at, AuthorId: this.userId };
    list.items.push(item);
    list.versions.set(item.Id, [{ ...item }]);
    return { ...item };
  }

  /** $expand=Author: the author's name, as SharePoint gives it. */
  private withAuthor(item: Item): Item {
    const who = this.people.get(item.AuthorId);
    return { ...item, Author: { Title: who?.Title ?? this.userName, EMail: who?.Email ?? "" } };
  }

  /** Change an item as someone would by hand (a new version, like SharePoint keeps). */
  edit(title: string, id: number, fields: Record<string, unknown>): void {
    const list = this.lists.get(title);
    const item = list?.items.find((i) => i.Id === id);
    if (!list || !item) throw new Error(`não há o item ${id} em ${title}`);
    Object.assign(item, fields, { Modified: this.now() });
    list.versions.get(id)?.push({ ...item });
  }

  private itemRoute(list: FakeList, id: number, method: string, body: Record<string, unknown>): unknown {
    const item = list.items.find((i) => i.Id === id);
    if (!item) throw Object.assign(new Error("Item does not exist."), { status: 404 });
    if (method === "DELETE") {
      list.items.splice(list.items.indexOf(item), 1);
      return undefined;
    }
    if (method === "MERGE") {
      Object.assign(item, body, { Modified: this.now() });
      list.versions.get(id)?.push({ ...item });
      return undefined;
    }
    return { ...item };
  }
}

function reply(status: number, body: unknown): SPHttpClientResponse {
  const text = body === undefined ? "" : JSON.stringify(body);
  return new Response(status === 200 && !text ? null : text, { status: status === 200 && !text ? 204 : status }) as unknown as SPHttpClientResponse;
}

/** $filter (a eq b [and ...]), $orderby (a [desc], b) and $top over the items. */
function query(items: Item[], search: string): Item[] {
  const params = new URLSearchParams(search);
  let out = items.filter((i) => matches(i, params.get("$filter") ?? ""));
  const order = params.get("$orderby");
  if (order) out = [...out].sort(byOrder(order));
  const top = Number(params.get("$top") ?? 100);
  return out.slice(0, top).map((i) => ({ ...i }));
}

const COMPARE: Record<string, (a: number | string, b: number | string) => boolean> = {
  eq: (a, b) => a === b,
  ne: (a, b) => a !== b,
  ge: (a, b) => a >= b,
  gt: (a, b) => a > b,
  le: (a, b) => a <= b,
  lt: (a, b) => a < b,
};

/** `a eq 1`, `Name eq 'x'`, `Created ge datetime'2026-12-01T00:00:00Z'`, joined by `and`. */
function matches(item: Item, filter: string): boolean {
  if (!filter) return true;
  return filter.split(" and ").every((clause) => {
    const m = /^(\w+) (eq|ne|ge|gt|le|lt) (.+)$/.exec(clause.trim());
    if (!m) throw new Error(`filtro que o falso não sabe ler: ${clause}`);
    const date = /^datetime'(.+)'$/.exec(m[3]);
    const want = date ? new Date(date[1]).toISOString() : m[3].startsWith("'") ? m[3].slice(1, -1) : Number(m[3]);
    if (date && (item[m[1]] === undefined || item[m[1]] === null)) return false;
    const have = date ? new Date(String(item[m[1]])).toISOString() : item[m[1]];
    return COMPARE[m[2]](have as number | string, want);
  });
}

function byOrder(order: string): (a: Item, b: Item) => number {
  const keys = order.split(",").map((k) => k.trim().split(" "));
  return (a, b) => {
    for (const [key, dir] of keys) {
      const x = a[key] as number | string;
      const y = b[key] as number | string;
      if (x === y) continue;
      return (x < y ? -1 : 1) * (dir === "desc" ? -1 : 1);
    }
    return 0;
  };
}
