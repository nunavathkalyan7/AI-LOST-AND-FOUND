"use client";

import { useCallback, useEffect, useRef, useState } from "react";

const filters = { all: "All items", lost: "Lost", found: "Found" };
const statuses = {
  pending: "Photo analysis is in progress.",
  partial: "Some photo analysis services were unavailable.",
  unavailable: "Photo analysis was unavailable. Matching can still use report details.",
};

async function api(url, options) {
  const response = await fetch(url, { cache: "no-store", ...options });
  const data = await response.json().catch(() => null);
  if (url === "/api/board" && response.status === 404) {
    throw new Error("The running backend needs an update. Stop the project launcher, run python ..\\start.py from the backend folder, then retry.");
  }
  if (!response.ok || data === null) {
    throw new Error(data?.error || (typeof data?.detail === "string" && data.detail) || "Could not connect to the reporting service. Try again.");
  }
  return data;
}

function Badge({ kind }) {
  return <span className={`badge ${kind}`}>{filters[kind]}</span>;
}

function ReporterContact({ contact, onSignIn }) {
  let href;
  if (/^[^\s@?#]+@[^\s@?#]+\.[^\s@?#]+$/.test(contact || "")) href = "mailto:" + contact;
  else if (/^\+?[\d ().-]{7,}$/.test(contact || "")) href = "tel:" + contact.replace(/[^+\d]/g, "");
  return <div className="reporter">
    <span className="contact-label">Reporter contact</span>
    {href ? <a href={href}>{contact}</a> : contact ? <span>{contact}</span> :
      onSignIn ? <button type="button" onClick={onSignIn}>Sign in to view contact</button> : <span>No contact was supplied for this report.</span>}
  </div>;
}

function ReportCard({ report, onSignIn }) {
  return (
    <article className="card">
      <div className="card-image">
        <img src={report.photo} alt={report.name} loading="lazy" />
        <Badge kind={report.kind} />
      </div>
      <div className="card-body">
        <h3>{report.name}</h3>
        <p>{report.description}</p>
        <p className="meta">{report.location} &middot; {new Date(report.created_at).toLocaleDateString(undefined, {dateStyle: "medium"})}</p>
        {report.reasons?.length > 0 && <p className="meta">{report.reasons.join(" · ")}</p>}
        <ReporterContact contact={report.contact} onSignIn={onSignIn} />
      </div>
    </article>
  );
}

export default function Home() {
  const [view, setView] = useState("browse");
  const [filter, setFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [reports, setReports] = useState(null);
  const [mine, setMine] = useState(null);
  const [boardError, setBoardError] = useState("");
  const [mineError, setMineError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [kind, setKind] = useState("lost");
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState("");
  const [notice, setNotice] = useState("");
  const [email, setEmail] = useState(null);
  const [register, setRegister] = useState(false);
  const [authError, setAuthError] = useState("");
  const [authBusy, setAuthBusy] = useState(false);
  const authDialog = useRef(null);
  const pendingReport = useRef(null);
  const dialog = useRef(null);
  const form = useRef(null);
  const boardRequest = useRef(0);
  const mineRequest = useRef(0);

  const loadBoard = useCallback(async () => {
    const request = ++boardRequest.current;
    try {
      const data = await api("/api/board");
      if (request === boardRequest.current) {
        setReports(data.reports);
        setEmail(data.email);
        setBoardError("");
      }
    } catch (error) {
      if (request === boardRequest.current) setBoardError(error.message);
    }
  }, []);

  const loadMine = useCallback(async () => {
    const request = ++mineRequest.current;
    try {
      const data = await api("/api/mine");
      if (request === mineRequest.current) {
        setMine(data);
        setMineError("");
      }
      return true;
    } catch (error) {
      if (request === mineRequest.current) setMineError(error.message);
      return false;
    }
  }, []);

  async function refreshMatches() {
    setRefreshing(true);
    try {
      if (await loadMine()) setNotice("Matches are up to date.");
    } finally {
      setRefreshing(false);
    }
  }

  useEffect(() => {
    loadBoard();
    loadMine();
    const interval = setInterval(() => {
      if (!document.hidden) loadMine();
    }, 8000);
    return () => clearInterval(interval);
  }, [loadBoard, loadMine]);

  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 5000);
    return () => clearTimeout(timer);
  }, [notice]);

  function openReport(nextKind) {
    if (!email) {
      pendingReport.current = nextKind;
      openAuth();
      return;
    }
    showReport(nextKind);
  }

  function openAuth() {
    setAuthError("");
    setRegister(false);
    authDialog.current.showModal();
  }

  async function authenticate(event) {
    event.preventDefault();
    const fields = Object.fromEntries(new FormData(event.currentTarget));
    setAuthBusy(true);
    setAuthError("");
    try {
      const user = await api("/api/auth/" + (register ? "register" : "login"), {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(fields)
      });
      setEmail(user.email);
      setReports(null);
      const kind = pendingReport.current;
      authDialog.current.close();
      if (kind === "mine") setView("mine");
      else if (kind) showReport(kind);
      loadBoard();
      loadMine();
    } catch (error) { setAuthError(error.message); }
    finally { setAuthBusy(false); }
  }

  async function logout() {
    try {
      await api("/api/auth/logout", {method:"POST"});
      ++mineRequest.current;
      setEmail(null);
      setReports(null);
      loadBoard();
      setMine([]);
      setView("browse");
    } catch (error) { setNotice(error.message); }
  }

  async function removeReport(report) {
    if (!window.confirm("Remove your report for " + report.name + " and its photo?")) return;
    try {
      await api("/api/reports/" + report.id, {method:"DELETE"});
      await Promise.all([loadMine(), loadBoard()]);
      setNotice("Your report has been removed.");
    } catch (error) { setNotice(error.message); }
  }

  function showReport(nextKind) {
    form.current.reset();
    setKind(nextKind);
    setFormError("");
    dialog.current.showModal();
    form.current.elements.namedItem("name").focus();
  }

  async function submitReport(event) {
    event.preventDefault();
    if (submitting) return;
    const data = new FormData(event.currentTarget);
    if (data.get("photo").size > 8 * 1024 * 1024) {
      setFormError("The photo must be 8 MB or smaller.");
      return;
    }
    setSubmitting(true);
    setFormError("");
    try {
      await api("/api/reports", { method: "POST", body: data });
      dialog.current.close();
      setView("mine");
      setNotice("Report posted. Possible matches appear in My reports.");
      loadMine();
      loadBoard();
    } catch (error) {
      setFormError(error.message);
    } finally {
      setSubmitting(false);
    }
  }

  const terms = search.toLowerCase().trim().split(/\s+/);
  const visible = reports?.filter((report) => {
    const details = [report.name, report.description, report.location].join(" ").toLowerCase();
    return (filter === "all" || report.kind === filter) && terms.every((term) => details.includes(term));
  });
  const count = mine?.reduce((total, report) => total + report.matches.length, 0) ?? 0;

  return (
    <>
      <header className="top">
        <div className="wrap top-inner">
          <a className="brand" href="/"><span aria-hidden="true" className="brand-icon">&amp;</span> Campus Lost &amp; Found</a>
          <nav className="flex flex-wrap gap-2.5" aria-label="Main navigation">
            <button className="nav-link" aria-current={view === "browse" ? "page" : undefined} onClick={() => { setView("browse"); loadBoard(); }}>Browse</button>
            <button className="nav-link" aria-current={view === "mine" ? "page" : undefined} onClick={() => {
              if (!email) {
                pendingReport.current = "mine";
                openAuth();
                return;
              }
              setView("mine");
              loadMine();
            }}>
              My reports {count > 0 && <span className="rounded-full bg-lime-200 px-1.5">{count}</span>}
            </button>
            <button className="nav-link" title={email || undefined} onClick={email ? logout : openAuth}>{email ? "Sign out" : "Sign in"}</button>
          </nav>
        </div>
      </header>
      <main className="wrap">
        <section className="hero">
          <div>
            <h1>Lost on <em>campus?</em></h1>
            <p>Search the campus board or post a report to help an item find its way back.</p>
            <div className="flex flex-wrap gap-2.5">
              <button className="primary" onClick={() => openReport("lost")}>Report lost item</button>
              <button className="outline" onClick={() => openReport("found")}>Report found item</button>
            </div>
          </div>
          <div className="still-life" aria-hidden="true">
            <div className="orbit" />
            <div className="book"><i /><b /></div>
            <div className="tag"><i /></div>
            <div className="key"><i /></div>
          </div>
        </section>

        {view === "browse" ? (
          <section aria-labelledby="browse-heading">
            <div className="section-head">
              <h2 id="browse-heading">The campus board</h2>
              <label className="search">
                <span aria-hidden="true" className="search-icon" />
                <input type="search" aria-label="Search items or locations" placeholder="Search items or locations" value={search} onChange={(event) => setSearch(event.target.value)} />
              </label>
            </div>
            <div className="filters flex flex-wrap gap-2.5" role="group" aria-label="Filter reports">
              {Object.entries(filters).map(([value, label]) => (
                <button key={value} aria-pressed={filter === value} onClick={() => setFilter(value)}>{label}{reports && <span className="filter-count">{value === "all" ? reports.length : reports.filter(report => report.kind === value).length}</span>}</button>
              ))}
            </div>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-live="polite">
              {boardError && <p className="empty">{boardError} <button className="font-bold underline" onClick={loadBoard}>Retry</button></p>}
              {visible?.map((report) => <ReportCard key={report.id} report={report} onSignIn={email ? undefined : openAuth} />)}
              {!boardError && !visible?.length && (
                <p className="empty">{!reports ? "Loading reports." : reports.length ? "No reports match your search." : "No items have been reported yet."}</p>
              )}
            </div>
          </section>
        ) : (
          <section aria-labelledby="mine-heading">
            <div className="section-head">
              <div><h2 id="mine-heading">My reports</h2><p>Your reports and possible matches.</p></div>
              <button className="outline" disabled={refreshing} onClick={refreshMatches}>{refreshing ? "Refreshing…" : "Refresh matches"}</button>
            </div>
            <div aria-live="polite">
              {mineError && <p className="empty">{mineError}</p>}
              {!mineError && !mine?.length && <p className="empty">{mine ? "No reports to display." : "Loading your reports."}</p>}
              {mine?.map((report) => (
                <article key={report.id} className="owner-card">
                  <Badge kind={report.kind} />
                  <h3 className="text-lg font-bold">{report.name}</h3>
                  <p className="meta">{report.location}</p>
                  <ReporterContact contact={report.contact} />
                  <button className="outline" onClick={() => removeReport(report)}>Remove my report</button>
                  {statuses[report.analysis] && <p className="meta">{statuses[report.analysis]}</p>}
                  {report.matches.length ? (
                    <>
                      <h4 className="font-bold">Possible matches</h4>
                      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                        {report.matches.map((match) => <ReportCard key={match.id} report={match} />)}
                      </div>
                    </>
                  ) : <p className="meta">No possible matches yet.</p>}
                </article>
              ))}
            </div>
          </section>
        )}
        {notice && <p id="notice" role="status">{notice}</p>}
      </main>
      <footer className="wrap">Campus Lost &amp; Found</footer>
      <dialog ref={authDialog} aria-labelledby="auth-title" onClose={event => { pendingReport.current = null; event.currentTarget.querySelector("form").reset(); }}>
        <div className="dialog-head">
          <h2 id="auth-title">{register ? "Create an account" : "Sign in"}</h2>
          <button className="close" aria-label="Close sign in" onClick={() => authDialog.current.close()}>×</button>
        </div>
        <form onSubmit={authenticate} method="post">
          <label>Email<input type="email" name="email" autoComplete="email" required maxLength={254}/></label>
          <label>Password<input type="password" name="password" autoComplete={register ? "new-password" : "current-password"} required minLength={8} maxLength={128}/></label>
          {register && <p className="hint">Use at least 8 characters.</p>}
          {authError && <p role="alert">{authError}</p>}
          <button className="primary" disabled={authBusy}>{register ? "Create account" : "Sign in"}</button>
          <button className="outline" type="button" onClick={() => {setRegister(!register); setAuthError("");}}>{register ? "Use an existing account" : "Create a new account"}</button>
        </form>
      </dialog>
      <dialog ref={dialog} aria-labelledby="form-title" onCancel={(event) => { if (submitting) event.preventDefault(); }}>
        <div className="dialog-head">
          <h2 id="form-title">Report a {kind} item</h2>
          <button type="button" className="close" aria-label="Close report form" disabled={submitting} onClick={() => dialog.current.close()}>×</button>
        </div>
        <form ref={form} onSubmit={submitReport}>
          <input type="hidden" name="kind" value={kind} />
          <label>Item name<input name="name" required minLength={2} maxLength={80} placeholder="e.g. Black backpack" /></label>
          <label>Description<textarea name="description" required minLength={2} maxLength={600} rows={3} placeholder="Add the colour, brand, and any distinctive marks" /></label>
          <label>Where was it {kind}?<input name="location" required minLength={2} maxLength={120} placeholder="e.g. Central Library, first floor" /></label>
          <label>Contact details<input name="contact" required minLength={2} maxLength={120} placeholder="Email address or phone number" /></label>
          <p className="hint">Signed-in users can see these contact details on your report.</p>
          <label>Item photo<input type="file" name="photo" required accept="image/jpeg,image/png,image/webp" /></label>
          <p className="hint">Choose a JPG, PNG, or WebP up to 8 MB. The photo appears on the campus board.</p>
          {formError && <p id="form-error" role="alert">{formError}</p>}
          <button type="submit" className="primary" disabled={submitting}>{submitting ? "Posting…" : "Post report"}</button>
        </form>
      </dialog>
    </>
  );
}
