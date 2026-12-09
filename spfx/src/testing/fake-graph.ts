/**
 * Microsoft Graph in memory, for tests: each route a method and a path pattern, answered with
 * JSON; every call is kept.
 *
 *   const graph = new FakeGraph().on("GET", /^\/me\/calendarView/, { value: [...] });
 *   services.graph = graph;
 *   graph.calls   // [["GET", "/me/calendarView?..."], ...]
 */

import type { Graph } from "../core/graph";
import { graphError } from "../core/graph";

type Answer = unknown | ((path: string, body: unknown) => unknown);

export class FakeGraph implements Graph {
  readonly calls: [string, string, unknown?][] = [];
  private readonly routes: [string, RegExp, Answer][] = [];
  refuse = false; // as if the permissions were never approved

  on(method: string, path: RegExp, answer: Answer): this {
    this.routes.push([method, path, answer]);
    return this;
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
    this.calls.push([method, path, body]);
    if (this.refuse) throw graphError(403, "");
    const route = this.routes.find(([m, p]) => m === method && p.test(path));
    if (!route) throw graphError(404, "");
    const answer = route[2];
    return (typeof answer === "function" ? (answer as (p: string, b: unknown) => unknown)(path, body) : answer) as T;
  }
}
