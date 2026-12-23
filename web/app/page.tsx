import type { Metadata } from "next";
import Bot, { AskBot, Dots, HeroBot } from "@/components/Bot";
import Demo from "@/components/Demo";
import { HeaderButtons } from "@/components/Login";
import { Icon, Logo } from "@/components/ui";
import { ABOUT, SHARE, SITE } from "./site";

export const metadata: Metadata = { alternates: { canonical: "/" }, openGraph: { ...SHARE, url: "/" } };

const MAC = process.env.NEXT_PUBLIC_MAC_URL;
const WIN = process.env.NEXT_PUBLIC_WINDOWS_URL;

const FAQ = [
  ["Does it test against the real provider?", "Not yet. Cases run against a mock provider built for each run. Once they pass, you run the same cases in the provider's own UAT environment, which has the final say."],
  ["Which specs can it read?", "PDFs with readable text, up to 20 MB and 200 pages. Scanned documents are not supported. You need a key from an AI provider for your own specs. The two sample specs work without one."],
  ["Who sees my spec?", "It is stored where Spec2Prod runs, and it is sent to the AI provider you choose. Your keys are encrypted and never shown again."],
  ["Can it merge code or email a provider by itself?", "It never merges. It opens a pull request on its own branch. Emails wait as drafts unless you turn on automatic sending, and then they only go to the address you typed."],
  ["Which language is the generated client?", "Python, using only the standard library."],
];

const MADE_FOR = ["Credit bureau reports", "AePS", "BBPS bill payments", "Payouts", "KYC checks", "Payment gateways", "Account statements", "Mandates"];

/** Tells search engines what this is. Only facts that are also on the page. */
const FACTS = {
  "@context": "https://schema.org",
  "@graph": [
    { "@type": "WebSite", "@id": `${SITE}/#site`, url: `${SITE}/`, name: "Spec2Prod" },
    { "@type": "SoftwareApplication", name: "Spec2Prod", url: `${SITE}/`, description: ABOUT, applicationCategory: "DeveloperApplication", operatingSystem: "Web", image: `${SITE}/icon-512.png`, creator: { "@type": "Organization", name: "Caffeine Coders" } },
    { "@type": "FAQPage", mainEntity: FAQ.map(([q, a]) => ({ "@type": "Question", name: q, acceptedAnswer: { "@type": "Answer", text: a } })) },
  ],
};

/** Who does what, in order. */
const TURNS: ["you" | "bot", string, string][] = [
  ["you", "Upload the PDF", "Import your repo too, if you want it inside your product."],
  ["bot", "Reads every page", "Lists the endpoints, fields and error codes, each with its page number."],
  ["you", "Settle what is unclear", "Pick an answer, or send the question to the provider."],
  ["bot", "Builds, tests and fixes", "Writes the client and its UAT cases, then works until they pass."],
  ["you", "Approve the results", "Every case comes with its request and response."],
  ["bot", "Fills the sign-off pack", "Completes the checklist and drafts the go-live email."],
  ["you", "Merge when you are happy", "The pull request waits for you. The bot never merges."],
];

export default function Landing() {
  return (
    <div className="land">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(FACTS).replace(/</g, "\\u003c") }} />
      <header><Logo /><nav><a href="#how">What it does</a><a href="#ask">Ask the bot</a><a href="#get">Get it</a><a href="#faq">Questions</a><HeaderButtons /></nav></header>
      <main>
        <section className="hero">
          <Dots />
          <HeroBot />
          <h1>Bank and bureau APIs, from PDF to signed off</h1>
          <p>Upload the provider&apos;s spec. Spec2Prod writes the integration, tests it, fixes what fails and prepares the sign-off pack.</p>
          <div className="inline"><a className="btn lav" href="/app/">Try it with a sample spec</a><a className="btn outline" href="#how">See what it does</a></div>
          <Demo />
        </section>

        <section className="made"><h2>Made for the specs that arrive as PDFs</h2>
          <div className="strip"><ul>{MADE_FOR.map((x) => <li key={x}>{x}</li>)}</ul><ul aria-hidden>{MADE_FOR.map((x) => <li key={x}>{x}</li>)}</ul></div></section>

        <section className="facts" aria-label="Results from the Sample Bureau run">
          <div><strong>10 to 0</strong><span>failing cases, after one fix the agent found in the spec</span></div>
          <div><strong>14</strong><span>UAT cases written from a 10-page PDF</span></div>
          <div><strong>3</strong><span>approvals from you along the way</span></div>
          <p>From the Sample Bureau run, a fictional spec tested against a mock provider.</p>
        </section>

        <section id="how"><h2>The slow parts of an integration, handled</h2>
          <div className="bento">
            <div className="card big"><div><h3>Every answer points to a page</h3><p>Endpoints, fields and error codes link back to the PDF. Where the spec contradicts itself, the agent asks you or drafts the question to the provider.</p></div>
              <div className="cites" aria-hidden><span>operatorId <em>p. 8</em></span><span>E117 <em>p. 8</em></span><span>testFlag <em>p. 4</em><em>p. 9</em></span><span>dateOfBirth <em>p. 5</em></span></div></div>
            <div className="card lavcard"><Icon name="wrench" size={20} /><h3>It fixes its own failures</h3><p>Each failed case is traced to the rule in the spec. The fix is remembered for the next integration with that provider.</p></div>
            <div className="card"><Icon name="check" size={20} /><h3>Sign-off, with evidence</h3><p>The provider&apos;s own checklist, filled in and ready to download with masked request logs.</p></div>
            <div className="card big"><div><h3>The rules, found for you</h3><p>RBI, UIDAI, CERT-In and data protection rules for the integration, even when the spec leaves them out.</p></div>
              <div className="cites" aria-hidden><span>Credit bureau rules <em>Subject covered</em></span><span>Data protection <em>Subject covered</em></span><span>Incident reporting <em>Not in the spec</em></span></div></div>
            <div className="card"><Icon name="code" size={20} /><h3>Agent view or code view</h3><p>Follow each step in plain words, or read the files and the exact lines it changed. Chat with it about either.</p></div>
            <div className="card big"><div><h3>Tests run in a sandbox</h3><p>Generated code can reach only the mock provider and write only to its own folder.</p></div>
              <div className="cites" aria-hidden><span>Mock provider <em>Allowed</em></span><span>Its own folder <em>Allowed</em></span><span>Everything else <em>Blocked</em></span></div></div>
            <div className="card"><Icon name="mail" size={20} /><h3>Everyone stays posted</h3><p>Your team hears on Slack or email. The provider hears from your own address.</p></div>
            <div className="card big flip"><div><h3>Use the AI you already pay for</h3><p>Claude, Gemini, OpenAI, OpenRouter, Groq, or a model running on your own computer.</p></div>
              <div className="orbit" aria-hidden><span className="round lav"><Icon name="plug" size={20} /></span>{["Claude", "Gemini", "OpenAI", "OpenRouter", "Groq", "Your own"].map((x) => <i key={x}>{x}</i>)}</div></div>
            <div className="card big full"><div><h3>It works inside your product</h3><p>Import a repo from GitHub and say what you need. The agent finds the right place in your code, connects the tested integration and opens the pull request.</p></div>
              <div className="cites" aria-hidden><span>app/loans.py <em>Checks credit first</em></span><span>app/sample_bureau <em>Tested client</em></span><span>tests/test_loans.py <em>New cases</em></span></div></div>
            <div className="card big full"><div><h3>When the spec changes, upload the new version</h3><p>See what changed and what can break your client. Answers and fixes that still apply are kept, and the pull request lists the differences.</p></div>
              <div className="cites" aria-hidden><span>enquiryPurpose <em>New, mandatory</em></span><span>dateOfBirth <em>New format</em></span><span>mobileNo <em>Now mandatory</em></span><span>Access code <em>10 minutes, was 15</em></span></div></div>
          </div>
        </section>

        <section><h2>You decide. The bot does the typing.</h2>
          <ol className="turns">{TURNS.map(([who, t, d]) => <li key={t} className={who === "bot" ? "its" : ""}><div className={`card ${who === "bot" ? "lavcard" : ""}`}><small>{who === "bot" ? "The bot" : "You"}</small><h3>{t}</h3><p>{d}</p></div></li>)}</ol>
        </section>

        <section id="ask"><h2>Ask the bot</h2><AskBot /></section>

        <section id="get"><h2>Use it where you work</h2>
          <div className="gets">
            <div className="card lavcard"><h3>Cloud</h3><p>Import a repo from GitHub and get a pull request in it.</p><a className="btn black" href="/app/">Open</a></div>
            <div className="card"><h3>Mac</h3><p>Specs, code and keys stay on your computer. If you connect an AI provider, the spec is sent to that provider.</p>{MAC ? <a className="btn white" href={MAC}>Download for Mac</a> : <span className="tag">Not released yet</span>}</div>
            <div className="card"><h3>Windows</h3><p>The same app. Tests need the cloud version, because Windows has no built-in sandbox we can use.</p>{WIN ? <a className="btn white" href={WIN}>Download for Windows</a> : <span className="tag">Not released yet</span>}</div>
          </div>
        </section>

        <section id="faq" className="faq"><h2>Questions</h2><div>{FAQ.map(([q, a]) => <details key={q}><summary>{q}<Icon name="plus" /></summary><p>{a}</p></details>)}</div></section>

        <section className="card lavcard last"><Bot mood="happy" /><h2>Start with a sample spec</h2><p>No key or sign-up is needed on your own computer.</p><a className="btn black" href="/app/">Open Spec2Prod</a></section>
      </main>
      <footer className="foot"><Logo /><p>All sample providers are fictional. Built by Caffeine Coders for the UNTHOUGHT Buildathon. <a href="/data/">How your data is handled</a></p></footer>
    </div>
  );
}
