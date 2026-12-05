// Shared metadata for link previews (WhatsApp, iMessage, Slack, ...).

export const SITE_NAME = "Find A Room";
export const DESCRIPTION = "Find a free UCL study room for your group in seconds, and know how far ahead to book.";

// Absolute URLs are needed for previews. Vercel provides the production address at build time.
export const SITE_URL = process.env.VERCEL_PROJECT_PRODUCTION_URL
  ? `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}`
  : "http://localhost:3000";
