/**
 * Start-up: from the web part's context to the Services every module gets.
 *
 *   const services = await boot(context.spHttpClient, siteUrl, pageUser, graphToken);
 *
 * Makes the lists that are missing (an owner of the site, the first time), reads the settings,
 * and finds who the user is on the BAIO site (their id is the Author of their items).
 */

import { SPHttpClient } from "@microsoft/sp-http";

import { loadSettings } from "./config";
import type { CurrentUser, Services } from "./context";
import { GraphRest } from "./graph";
import { ensureLists } from "./lists";
import { type SpHttp, SpRest } from "./sharepoint";

const MANAGE_WEB = 0x40000000; // SPPermission.manageWeb, in the Low half of the permission mask

export interface PageUser {
  displayName: string;
  email: string;
  loginName: string;
}

async function currentUser(sp: SpRest, page: PageUser): Promise<CurrentUser> {
  const [me, permissions] = await Promise.all([
    sp.get<{ Id: number; Title: string; Email: string; LoginName: string }>("/_api/web/currentuser?$select=Id,Title,Email,LoginName"),
    sp.get<{ High: string; Low: string }>("/_api/web/effectiveBasePermissions"),
  ]);
  return {
    spId: me.Id,
    login: me.LoginName || page.loginName,
    email: me.Email || page.email,
    name: me.Title || page.displayName,
    isAdmin: (Number(permissions.Low) & MANAGE_WEB) !== 0,
  };
}

/** `graphToken`: a token for Microsoft Graph, from the user's Entra session. */
export async function boot(http: SpHttp, siteUrl: string, page: PageUser, graphToken: () => Promise<string>): Promise<Services> {
  const sp = new SpRest(http, SPHttpClient.configurations.v1, siteUrl.replace(/\/$/, ""));
  await ensureLists(sp);
  const [settings, user] = await Promise.all([loadSettings(sp), currentUser(sp, page)]);
  const fetchFn = window.fetch.bind(window);
  return { sp, settings, user, fetch: fetchFn, graph: new GraphRest(graphToken, fetchFn) };
}
