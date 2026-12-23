export type Attempt = { at: string; passed: number; failed: number };
export type Summary = {
  id: string; name: string; status: "running" | "waiting" | "failed" | "done"; stage: Stage; gate: string | null; engine: string;
  created: string; updated: string; pr_url: string; error: string; repo: string; attempts: Attempt[]; passed: number; total: number;
  fixes: number; signed: number; items: number; previous_name: string; changes: number; integrate: boolean; auto: boolean;
};
export type Change = { kind: "added" | "changed" | "removed"; area: string; name: string; detail: string; breaking: boolean; page: number; where: string };
export type ProductChange = { file: string; round: number; new: boolean; why: string[]; diff: string; added: number; removed: number };
export type Stage = "read" | "build" | "test" | "integrate" | "prove" | "ship" | "pr";
export type Field = { name: string; kind: string; required: boolean; max_length: number | null; description: string; example: string; page: number };
export type Question = { id: string; field: string; kind: string; text: string; why: string; options: { label: string; value: string }[]; suggested: string; pages: number[] };
export type Model = {
  provider: string; title: string; version: string; summary: string;
  auth: { kind: string; code_header: string; code_path: string; ttl_minutes: number | null; credential_headers: string[]; page: number };
  environments: { name: string; base_url: string; page: number }[];
  endpoints: { id: string; name: string; method: string; path: string; fixed_headers: { name: string; value: string }[]; fields: Field[]; page: number }[];
  errors: { code: string; http_status: number; message: string; meaning: string; page: number }[];
  questions: Question[];
};
export type Message = {
  id: string; run: string; run_name: string; audience: string; kind: string; channel: string; to: string; subject: string; body: string;
  attachments: string[]; status: "draft" | "sending" | "sent" | "failed"; error: string; created: string; sent: string | null;
};
export type Event = { id: string; kind: string; stage: Stage; title: string; detail: string; at: string; file?: string; product?: string; url?: string; pages?: number[] };
export type Case = { id: string; title: string; kind: string; input: Record<string, string>; expect: { ok: boolean; code: string | null }; page: number };
export type Run = Omit<Summary, "attempts" | "changes"> & {
  previous: string; changes: Change[]; carried: Record<string, string>; code_changes: { file: string; diff: string; added: number; removed: number }[]; has_next_sample: boolean;
  request: string; product: { repo: string; client_dir: string; summary: string; changes: ProductChange[] } | null;
  summary: Summary; contact_email: string; model: Model | null; answers: Record<string, string>; independent_mock: boolean | null;
  attempts: (Attempt & { results: { id: string; passed: boolean; got: { ok: boolean; code: string | null } }[] })[];
  patches: { file: string; why: string; diff: string; at: string }[];
  checklist: { id: string; area: string; requirement: string; status: string; note: string; page: number }[];
  events: Event[]; chat: { id: string; from: "you" | "agent"; text: string; engine?: string }[]; messages: Message[]; cases: Case[];
  policies: { country: string; kinds: string[]; status: "ready" | "searching"; error: string; searched: string | null; checked: string; items: Policy[] } | null;
};
export type Policy = {
  id: string; title: string; authority: string; reference: string; status: string; url: string; who: string; points: string[]; note: string;
  mention: "named" | "covered" | "missing"; pages: number[]; why: string; source: "rulebook" | "web" | "memory";
};
export type PolicyCount = { id: string; name: string; country: string; kinds: string[]; status: string; named: number; covered: number; missing: number };
export type Pull = { state: "open" | "closed" | "merged"; conflict: boolean; checks: { name: string; url: string; result: "running" | "passed" | "failed" }[] | null };
export type Settings = { provider_email: "ask" | "auto"; team_updates: boolean; team_email: string };
export type AI = { id: string; name: string; keys: string; connected: boolean; ready: boolean; model: string };
export type State = {
  mode: "local" | "cloud"; signed_in: boolean; sign_in_with: Record<string, boolean>; samples: string[]; sandbox: boolean; github_app: boolean;
  admin?: boolean; notice?: string; user?: { name: string; login: string; avatar: string }; engine?: string; engine_name?: string; engine_model?: string; ai?: AI[]; connections?: Record<string, { label: string; at: string }>; settings?: Settings;
};
export type Memory = { id: string; provider: string; rule: { field: string; rule: string; arg: string; source: string }; at: string };

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const form = body instanceof FormData;
  let r: Response;
  try {
    r = await fetch(path, { method, headers: body && !form ? { "Content-Type": "application/json" } : undefined, body: form ? body : body ? JSON.stringify(body) : undefined });
  } catch {
    throw new Error("Spec2Prod is not responding. Check that it is still running.");
  }
  const data = await r.json().catch(() => null);
  if (!r.ok) throw new Error(typeof data?.detail === "string" ? data.detail : "That did not work. Try again.");
  return data as T;
}

export const STAGES: [Stage, string][] = [["read", "Read"], ["build", "Build"], ["test", "Test"], ["integrate", "Integrate"], ["prove", "Prove"], ["ship", "Ship"], ["pr", "Pull request"]];
/** Integrate only happens when the agent changes an imported product. */
export const stagesOf = (r: Pick<Summary, "integrate">) => STAGES.filter(([k]) => k !== "integrate" || r.integrate);
export const stageNo = (r: Pick<Summary, "integrate" | "stage">) => stagesOf(r).findIndex(([k]) => k === r.stage);

export function statusText(r: Pick<Summary, "status" | "stage">) {
  const name = STAGES.find(([k]) => k === r.stage)![1];
  return { running: `Working on ${name}`, waiting: "Needs your approval", failed: `Stopped at ${name}`, done: "Finished" }[r.status];
}

export function when(iso: string) {
  const d = new Date(iso);
  const today = d.toDateString() === new Date().toDateString();
  return d.toLocaleString(undefined, today ? { hour: "2-digit", minute: "2-digit" } : { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export async function logOut() {
  await api("/auth/logout", "POST").catch(() => {});
  // A full load, so nothing from the account stays in memory.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  location.assign("/login/?out=1");
}
