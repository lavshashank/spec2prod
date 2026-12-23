/** Where the public site lives. Set NEXT_PUBLIC_SITE_URL when building for another address. */
export const SITE = (process.env.NEXT_PUBLIC_SITE_URL ?? "https://spec2prod.fly.dev").replace(/\/$/, "");
export const TITLE = "Spec2Prod: AI agent for bank and credit bureau API integrations";
export const ABOUT = "Upload a bank, credit bureau or payment provider's PDF API spec. Spec2Prod writes the integration, tests it, fixes failures and prepares UAT sign-off.";
/** A page that sets its own openGraph replaces the layout's, so each one starts from this. */
export const SHARE = { type: "website" as const, siteName: "Spec2Prod", locale: "en_IN", images: [{ url: "/opengraph-image.png", width: 1200, height: 630, alt: "The Spec2Prod bot beside the words: Bank and bureau APIs, from PDF to signed off" }] };
