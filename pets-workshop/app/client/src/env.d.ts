/// <reference path="../.astro/types.d.ts" />

declare namespace App {
  interface Locals {
    /** Staff session token from the httpOnly cookie, set by middleware (Story 2.3). */
    staffToken?: string;
  }
}
