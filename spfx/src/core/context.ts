/**
 * What every service gets: SharePoint, the settings and who is using the page. Built once when
 * the web part starts (webparts/baio/BaioWebPart.ts) and passed down: no globals.
 */

import type { Settings } from "./config";
import type { Graph } from "./graph";
import type { SpRest } from "./sharepoint";

/** The person on the page, from their Entra session (SharePoint's pageContext). */
export interface CurrentUser {
  spId: number; // their id on the BAIO site: the Author of their items
  login: string;
  email: string;
  name: string;
  isAdmin: boolean; // can manage the BAIO site: the administration
}

export interface Services {
  sp: SpRest;
  settings: Settings;
  user: CurrentUser;
  /** fetch, injected so tests and later providers (Foundry with an Entra token) can swap it. */
  fetch: typeof fetch;
  /** Microsoft Graph as the user (mail, calendar, To Do, files); null where there is none (tests). */
  graph: Graph | null;
}
