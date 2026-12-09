/**
 * The BAIO web part: SharePoint gives it the user (their Entra session) and the site; it starts
 * the services (core/boot.ts) and draws the app (app/app.tsx).
 *
 * Its one property is the BAIO site, where the lists live: empty = the site of the page.
 * Best used as a full-page app ("SharePointFullPage") or alone on a one-column page.
 */

import { Version } from "@microsoft/sp-core-library";
import { type IPropertyPaneConfiguration, PropertyPaneTextField } from "@microsoft/sp-property-pane";
import { BaseClientSideWebPart } from "@microsoft/sp-webpart-base";
import * as React from "react";
import { createRoot, type Root } from "react-dom/client";

import * as strings from "BaioWebPartStrings";

import { App } from "../../app/app";
import { injectStyles } from "../../app/styles/inject";
import { boot } from "../../core/boot";
import type { Services } from "../../core/context";

export interface IBaioWebPartProps {
  siteUrl: string;
}

export default class BaioWebPart extends BaseClientSideWebPart<IBaioWebPartProps> {
  private root: Root | undefined;
  private started: Promise<Services> | undefined;

  public render(): void {
    injectStyles();
    this.root ??= createRoot(this.domElement);
    this.root.render(React.createElement(App, { start: this.start }));
  }

  /** The services, made once (a re-render, after the property pane, reuses them). */
  private readonly start = (): Promise<Services> => {
    const { pageContext } = this.context;
    const site = this.properties.siteUrl?.trim() || pageContext.web.absoluteUrl;
    this.started ??= boot(this.context.spHttpClient, site, {
      displayName: pageContext.user.displayName,
      email: pageContext.user.email,
      loginName: pageContext.user.loginName,
    }, this.graphToken);
    return this.started;
  };

  /** A token for Microsoft Graph, as the user (the permissions approved for the tenant). */
  private readonly graphToken = async (): Promise<string> => {
    const provider = await this.context.aadTokenProviderFactory.getTokenProvider();
    return provider.getToken("https://graph.microsoft.com");
  };

  protected onPropertyPaneFieldChanged(): void {
    this.started = undefined; // another site: start again
  }

  protected onDispose(): void {
    this.root?.unmount();
    this.root = undefined;
  }

  protected get dataVersion(): Version {
    return Version.parse("1.0");
  }

  protected getPropertyPaneConfiguration(): IPropertyPaneConfiguration {
    return {
      pages: [
        {
          header: { description: strings.PropertyPaneDescription },
          groups: [
            {
              groupName: strings.BasicGroupName,
              groupFields: [PropertyPaneTextField("siteUrl", { label: strings.SiteUrlFieldLabel })],
            },
          ],
        },
      ],
    };
  }
}
