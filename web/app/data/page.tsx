import type { Metadata } from "next";
import { SHARE } from "../site";
import Link from "next/link";
import { HeaderButtons } from "@/components/Login";
import { Logo } from "@/components/ui";

export const metadata: Metadata = { title: "How your data is handled, Spec2Prod", description: "What Spec2Prod stores, where your specs and code go, who can see them and how to delete everything.", alternates: { canonical: "/data/" }, openGraph: { ...SHARE, url: "/data/", title: "How your data is handled, Spec2Prod", description: "What Spec2Prod stores, where it goes and how to delete it." } };

const PARTS: [string, string[]][] = [
  ["What is stored", ["Your GitHub name, number and picture link, and the GitHub access you gave.", "The specs you upload, the code and reports made from them, your messages and chats, and how much AI you used.", "Keys and logins for the services you connect. These are encrypted and never shown again."]],
  ["Where it goes", ["The cloud version is stored on Fly.io in Singapore.", "Your spec, the generated code and test logs go to the AI provider you connect. If you import a repo, so do the parts of your code the agent reads.", "Email and Slack messages go through the accounts you connect. Pull requests go to GitHub.", "To find the policies behind an integration, Claude also searches the web. It is told to search for laws and topics only, not for anything from your spec."]],
  ["Your code", ["Importing makes a temporary copy of the repo. The copy is deleted once the pull request opens, or when you delete the integration.", "Files that usually hold secrets, such as .env and key files, are left out of the copy. A secret written inside ordinary code is not detected.", "The lines the agent changed stay with the integration until you delete it."]],
  ["Who can see it", ["Other users cannot see your work.", "Admins see your GitHub name, the names and status of your integrations, and usage totals. The admin portal does not show specs, code, messages or keys. Whoever runs the server can reach its disk."]],
  ["Deleting it", ["Delete one integration from its page, or everything from your Account page. Fixes the agent learned stay in Memory until you remove them.", "The host keeps daily disk backups for up to 5 days, so deleted data leaves those later. The admin log keeps a line for actions an admin took."]],
  ["Please do not upload", ["Real customer data, live credentials or documents you are not allowed to share. Test with sample identities only."]],
];

export default function Data() {
  return (
    <div className="land">
      <header><Link href="/" aria-label="Spec2Prod home"><Logo /></Link><nav><HeaderButtons /></nav></header>
      <main className="doc-page">
        <h1>How your data is handled</h1>
        <p className="muted">This describes the cloud version. On your own computer, everything stays in the Spec2Prod folder except what you send to the services you connect.</p>
        {PARTS.map(([t, lines]) => <section key={t}><h2>{t}</h2><ul>{lines.map((l) => <li key={l}>{l}</li>)}</ul></section>)}
      </main>
    </div>
  );
}
