"use client";
import { useState } from "react";
import { api, logOut, State } from "./api";
import { ErrorLine, Icon, Modal, useAction } from "./ui";

export default function Account({ state }: { state: State }) {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const { busy, error, run } = useAction();
  if (state.mode !== "cloud") return <><header className="top"><h1>Account</h1></header><p className="empty">Spec2Prod on your own computer has no accounts. Everything stays in this computer&apos;s Spec2Prod folder.</p></>;
  const login = state.user?.login ?? "";
  const remove = async (e: React.FormEvent) => {
    e.preventDefault();
    if (await run("delete", () => api("/api/account", "DELETE", { login: typed }))) await logOut();
  };
  return (
    <>
      <header className="top"><h1>Account</h1></header>
      <div className="stack narrow">
        <section className="card stack"><h3>{login}</h3><p className="muted">You log in with GitHub. A login lasts 7 days on each device.</p>
          <div className="inline"><button className="btn outline" onClick={logOut}><Icon name="logout" />Log out</button>{state.github_app && <a className="btn outline" href="/auth/github/install" target="_blank" rel="noreferrer">Choose repos on GitHub</a>}</div></section>
        <section className="card stack"><h3>Your data</h3><p className="muted">Read <a href="/data/">how your data is handled</a>. To delete one integration, open it in Integrations.</p>
          <button className="btn outline" onClick={() => setOpen(true)}>Delete my account</button></section>
      </div>
      {open && <Modal title="Delete your account" onClose={() => setOpen(false)}>
        <form onSubmit={remove}>
          <p>This deletes your specs, code, messages, saved keys and usage from Spec2Prod. It cannot be undone. Pull requests on GitHub stay, and so does the GitHub App until you <a href="https://github.com/settings/installations" target="_blank" rel="noreferrer">remove it there</a>.</p>
          <label>Type {login} to confirm<input value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" autoCapitalize="none" /></label>
          <ErrorLine>{error}</ErrorLine>
          <button className="btn white wide" disabled={typed.trim().toLowerCase() !== login.toLowerCase() || !!busy}>{busy ? "Deleting" : "Delete everything"}</button>
        </form>
      </Modal>}
    </>
  );
}
