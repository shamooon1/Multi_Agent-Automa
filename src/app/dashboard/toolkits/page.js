"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Boxes,
  CheckCircle2,
  Clock3,
  Filter,
  Link2Off,
  Loader2,
  PlugZap,
  RefreshCw,
  Users,
  Wrench,
  XCircle,
} from "lucide-react";

import { engineRequest } from "@/lib/api";

function domainsOf(toolkit) {
  return Array.isArray(toolkit?.domains) ? toolkit.domains : [];
}

function formatTimestamp(value) {
  if (!value) return "Never synced";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Unknown";
  return date.toLocaleString();
}

function connectionMeta(connection) {
  if (!connection) {
    return {
      label: "Connection unknown",
      className: "border-white/[0.08] bg-white/[0.03] text-gray-500",
      icon: Clock3,
      message: "Connection status has not been loaded.",
    };
  }
  if (connection.connected) {
    return {
      label: "Connected",
      className: "border-emerald-500/20 bg-emerald-500/10 text-emerald-300",
      icon: CheckCircle2,
      message: connection.message || "Composio account is connected.",
    };
  }
  if (!connection.available) {
    return {
      label: "Connection unavailable",
      className: "border-rose-500/20 bg-rose-500/10 text-rose-300",
      icon: XCircle,
      message: connection.message || connection.error || "Connection lookup failed.",
    };
  }
  return {
    label: "Not connected",
    className: "border-amber-500/20 bg-amber-500/10 text-amber-300",
    icon: Link2Off,
    message:
      connection.message || "No Composio account is connected for this user.",
  };
}

function syncMeta(status) {
  if (status === "synced") {
    return "border-emerald-500/20 bg-emerald-500/10 text-emerald-300";
  }
  if (status === "failed") {
    return "border-rose-500/20 bg-rose-500/10 text-rose-300";
  }
  return "border-amber-500/20 bg-amber-500/10 text-amber-300";
}

export default function ToolkitsPage() {
  const [toolkits, setToolkits] = useState([]);
  const [connections, setConnections] = useState({});
  const [domain, setDomain] = useState("all");
  const [selected, setSelected] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [connectionError, setConnectionError] = useState("");
  const [syncing, setSyncing] = useState(false);
  const [syncResults, setSyncResults] = useState([]);
  const [connectingSlug, setConnectingSlug] = useState("");
  const [syncProgress, setSyncProgress] = useState(null);
  const [connectNotice, setConnectNotice] = useState(null);

  const load = useCallback(async () => {
    const [toolkitResult, connectionResult] = await Promise.allSettled([
      engineRequest("/toolkits/"),
      engineRequest("/connections/"),
    ]);

    if (toolkitResult.status === "fulfilled") {
      setToolkits(Array.isArray(toolkitResult.value?.toolkits) ? toolkitResult.value.toolkits : []);
      setError("");
    } else {
      setError(toolkitResult.reason?.message || "Unable to load toolkits.");
    }

    if (connectionResult.status === "fulfilled") {
      const bySlug = {};
      for (const connection of connectionResult.value?.connections || []) {
        bySlug[connection.toolkit_slug] = connection;
      }
      setConnections(bySlug);
      setConnectionError("");
    } else {
      setConnections({});
      setConnectionError(
        connectionResult.reason?.message || "Unable to load connection status.",
      );
    }

    setLoading(false);
  }, []);

  useEffect(() => {
    let active = true;

    Promise.allSettled([
      engineRequest("/toolkits/"),
      engineRequest("/connections/"),
    ]).then(([toolkitResult, connectionResult]) => {
      if (!active) return;

      if (toolkitResult.status === "fulfilled") {
        setToolkits(
          Array.isArray(toolkitResult.value?.toolkits)
            ? toolkitResult.value.toolkits
            : [],
        );
        setError("");
      } else {
        setError(toolkitResult.reason?.message || "Unable to load toolkits.");
      }

      if (connectionResult.status === "fulfilled") {
        const bySlug = {};
        for (const connection of connectionResult.value?.connections || []) {
          bySlug[connection.toolkit_slug] = connection;
        }
        setConnections(bySlug);
        setConnectionError("");
      } else {
        setConnections({});
        setConnectionError(
          connectionResult.reason?.message || "Unable to load connection status.",
        );
      }

      setLoading(false);
    });

    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    // Composio sends the user back here after sign-in:
    // /dashboard/toolkits?connected=<slug>&status=success|failed
    const params = new URLSearchParams(window.location.search);
    const slug = params.get("connected");
    if (!slug) return;
    const status = (params.get("status") || "").toLowerCase();
    const failed = status && status !== "success" && status !== "active";
    window.history.replaceState(null, "", window.location.pathname);
    const timer = window.setTimeout(() => {
      setConnectNotice({
        ok: !failed,
        text: failed
          ? `Connecting ${slug} did not finish (${status}). Try again.`
          : `${slug} connected. You can use it in workflows now.`,
      });
    }, 0);
    return () => window.clearTimeout(timer);
  }, []);

  async function connectToolkit(slug) {
    setConnectingSlug(slug);
    setConnectNotice(null);
    try {
      const data = await engineRequest("/connections/authorize/", {
        method: "POST",
        body: { toolkit_slug: slug },
      });
      if (data?.status === "no_auth") {
        setConnectNotice({
          ok: true,
          text: `${slug} doesn't need a connection. Its tools work without signing in.`,
        });
        setConnectingSlug("");
        return;
      }
      if (!data?.redirect_url) throw new Error("No sign-in link was returned.");
      window.location.assign(data.redirect_url);
    } catch (connectError) {
      setConnectNotice({
        ok: false,
        text: connectError.message || `Could not start the ${slug} connection.`,
      });
      setConnectingSlug("");
    }
  }

  async function disconnectToolkit(slug) {
    if (!window.confirm(`Disconnect ${slug}? Workflows using it will stop working until you reconnect.`)) {
      return;
    }
    setConnectingSlug(slug);
    setConnectNotice(null);
    try {
      await engineRequest("/connections/disconnect/", {
        method: "POST",
        body: { toolkit_slug: slug },
      });
      setConnectNotice({ ok: true, text: `${slug} disconnected.` });
      await load();
    } catch (disconnectError) {
      setConnectNotice({
        ok: false,
        text: disconnectError.message || `Could not disconnect ${slug}.`,
      });
    } finally {
      setConnectingSlug("");
    }
  }

  function refreshCatalog() {
    setLoading(true);
    setError("");
    setConnectionError("");
    load();
  }

  const domains = useMemo(() => {
    const values = new Set();
    for (const toolkit of toolkits) {
      for (const value of domainsOf(toolkit)) values.add(value);
    }
    return Array.from(values).sort();
  }, [toolkits]);

  const filtered = useMemo(() => {
    if (domain === "all") return toolkits;
    return toolkits.filter((toolkit) => domainsOf(toolkit).includes(domain));
  }, [domain, toolkits]);

  const grouped = useMemo(() => {
    const groups = new Map();
    for (const toolkit of filtered) {
      const key =
        domain === "all" ? domainsOf(toolkit)[0] || "unassigned" : domain;
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(toolkit);
    }
    return Array.from(groups.entries()).sort(([a], [b]) => a.localeCompare(b));
  }, [domain, filtered]);

  const allFilteredSelected =
    filtered.length > 0 &&
    filtered.every((toolkit) => selected.includes(toolkit.slug));

  const failedResults = syncResults.filter((result) => result.status !== "synced");

  function toggleToolkit(slug) {
    setSelected((current) =>
      current.includes(slug)
        ? current.filter((value) => value !== slug)
        : [...current, slug],
    );
  }

  function toggleAllFiltered() {
    if (allFilteredSelected) {
      const visible = new Set(filtered.map((toolkit) => toolkit.slug));
      setSelected((current) => current.filter((slug) => !visible.has(slug)));
      return;
    }
    setSelected((current) =>
      Array.from(new Set([...current, ...filtered.map((toolkit) => toolkit.slug)])),
    );
  }

  async function syncSelected() {
    if (selected.length === 0) return;
    setSyncing(true);
    setError("");
    setSyncResults([]);
    try {
      const data = await engineRequest("/toolkits/sync/", {
        method: "POST",
        body: { toolkit_slugs: selected },
      });
      setSyncResults(Array.isArray(data?.results) ? data.results : []);
      await load();
    } catch (syncError) {
      setError(syncError.message || "Toolkit sync request failed.");
    } finally {
      setSyncing(false);
    }
  }

  async function syncAll() {
    // Every enabled toolkit, in small batches so each request stays short
    // and the page can show progress.
    const slugs = toolkits
      .filter((toolkit) => toolkit.is_enabled !== false)
      .map((toolkit) => toolkit.slug);
    if (slugs.length === 0) return;
    const BATCH = 4;
    setSyncing(true);
    setError("");
    setSyncResults([]);
    setConnectNotice(null);
    const collected = [];
    try {
      for (let start = 0; start < slugs.length; start += BATCH) {
        const batch = slugs.slice(start, start + BATCH);
        setSyncProgress({ done: start, total: slugs.length, current: batch.join(", ") });
        try {
          const data = await engineRequest("/toolkits/sync/", {
            method: "POST",
            body: { toolkit_slugs: batch },
          });
          if (Array.isArray(data?.results)) collected.push(...data.results);
        } catch (batchError) {
          for (const slug of batch) {
            collected.push({
              slug,
              status: "failed",
              message: batchError.message || "Sync request failed.",
            });
          }
        }
        setSyncResults([...collected]);
      }
      setSyncProgress({ done: slugs.length, total: slugs.length, current: "Enabling tools for agents" });
      let granted = 0;
      let clashes = [];
      try {
        const grant = await engineRequest("/toolkits/auto-grant/", { method: "POST" });
        granted = Number(grant?.granted || 0);
        clashes = Object.entries(grant?.clashes || {}).map(
          ([slug, agents]) => `${slug} (${agents.join(", ")})`,
        );
      } catch (grantError) {
        setError(grantError.message || "Tools synced, but enabling them for agents failed.");
      }
      const ok = collected.filter((result) => result.status !== "failed").length;
      setConnectNotice({
        ok: ok > 0,
        text:
          `Synced ${ok} of ${slugs.length} toolkits` +
          (granted ? `; enabled ${granted} safe tools for agents.` : ".") +
          (ok < slugs.length ? " Failed ones are listed below." : "") +
          (clashes.length
            ? ` Apps shared by custom agents: ${clashes.join("; ")}.`
            : " Every app now belongs to exactly one agent."),
      });
      await load();
    } finally {
      setSyncProgress(null);
      setSyncing(false);
    }
  }

  return (
    <div className="flex h-full flex-col bg-[#000000] text-white overflow-hidden selection:bg-white/20">
      <div className="absolute inset-0 bg-[radial-gradient(circle_at_top,rgba(255,255,255,0.02),transparent_50%)] pointer-events-none" />

      <header className="min-h-20 flex flex-wrap items-center justify-between gap-4 px-8 py-4 border-b border-white/[0.08] bg-[#000000]/80 backdrop-blur-md shrink-0 relative z-10">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-white flex items-center gap-2">
            <Wrench className="w-5 h-5 text-gray-400" />
            Toolkits
          </h1>
          <p className="text-[13px] text-gray-500 mt-1">
            Inspect database-managed Composio toolkits and sync catalog metadata.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Link
            href="/dashboard/agents"
            className="flex items-center gap-2 bg-[#0d0d0d] hover:bg-[#161616] border border-white/[0.12] text-white px-3.5 py-2 rounded-lg text-[13px] font-medium transition-all shadow-sm"
          >
            <Users className="w-4 h-4 text-gray-400" />
            Agent access
          </Link>
          <button
            type="button"
            onClick={refreshCatalog}
            disabled={loading || syncing}
            className="flex items-center gap-2 bg-[#0d0d0d] hover:bg-[#161616] disabled:opacity-40 border border-white/[0.12] text-white px-3.5 py-2 rounded-lg text-[13px] font-medium transition-all shadow-sm"
          >
            <RefreshCw className={`w-4 h-4 text-gray-400 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </header>

      <div className="flex-1 overflow-y-auto p-8 relative z-10">
        <div className="max-w-7xl mx-auto space-y-5">
          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-white/[0.08] bg-[#0a0a0a] p-3.5">
            <div className="flex items-center gap-2 text-[12px] text-gray-400">
              <Filter className="w-4 h-4 text-gray-500" />
              <span>Domain</span>
            </div>
            <select
              value={domain}
              onChange={(event) => setDomain(event.target.value)}
              className="bg-[#111] border border-white/[0.12] rounded-lg px-3 py-2 text-[12px] text-white focus:outline-none focus:ring-1 focus:ring-white/20"
            >
              <option value="all">All domains</option>
              {domains.map((value) => (
                <option key={value} value={value}>
                  {value}
                </option>
              ))}
            </select>

            <div className="h-5 w-px bg-white/[0.08]" />

            <button
              type="button"
              onClick={toggleAllFiltered}
              disabled={filtered.length === 0}
              className="text-[12px] text-gray-400 hover:text-white disabled:opacity-40 transition-colors"
            >
              {allFilteredSelected ? "Clear visible" : "Select visible"}
            </button>

            <span className="text-[12px] text-gray-500">
              {selected.length} selected
            </span>

            <button
              type="button"
              onClick={syncSelected}
              disabled={selected.length === 0 || syncing}
              className="ml-auto flex items-center gap-2 bg-white text-black disabled:bg-white/10 disabled:text-white/40 px-3.5 py-2 rounded-lg text-[12px] font-semibold transition-colors"
            >
              {syncing ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <RefreshCw className="w-4 h-4" />
              )}
              Sync selected
            </button>

            <button
              type="button"
              onClick={syncAll}
              disabled={syncing || toolkits.length === 0}
              className="flex items-center gap-2 border border-white/[0.12] text-white hover:bg-white/[0.06] disabled:opacity-40 px-3.5 py-2 rounded-lg text-[12px] font-semibold transition-colors"
            >
              {syncProgress ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <RefreshCw className="w-4 h-4" />
              )}
              {syncProgress
                ? `Syncing ${Math.min(syncProgress.done, syncProgress.total)}/${syncProgress.total}`
                : "Sync all"}
            </button>
          </div>

          {error && (
            <div className="flex items-start gap-3 rounded-xl border border-rose-500/20 bg-rose-500/[0.06] p-4 text-[13px] text-rose-200">
              <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
              <div>
                <p className="font-medium">Toolkit catalog error</p>
                <p className="mt-1 text-rose-300/80">{error}</p>
              </div>
            </div>
          )}

          {connectionError && (
            <div className="flex items-start gap-3 rounded-xl border border-amber-500/20 bg-amber-500/[0.06] p-4 text-[13px] text-amber-200">
              <PlugZap className="w-4 h-4 mt-0.5 shrink-0" />
              <div>
                <p className="font-medium">Connection status unavailable</p>
                <p className="mt-1 text-amber-300/80">{connectionError}</p>
              </div>
            </div>
          )}

          {syncProgress && (
            <div className="rounded-xl border border-white/[0.08] bg-white/[0.02] p-4 text-[12px] text-gray-300">
              <div className="mb-2 flex justify-between">
                <span>Syncing all toolkits… {syncProgress.current}</span>
                <span className="text-gray-500">
                  {syncProgress.done}/{syncProgress.total}
                </span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-white/[0.06]">
                <div
                  className="h-full rounded-full bg-white transition-all"
                  style={{ width: `${Math.round((syncProgress.done / syncProgress.total) * 100)}%` }}
                />
              </div>
            </div>
          )}

          {connectNotice && (
            <div
              className={`flex items-center gap-2 rounded-xl border p-4 text-[13px] ${
                connectNotice.ok
                  ? "border-emerald-500/20 bg-emerald-500/[0.05] text-emerald-200"
                  : "border-rose-500/20 bg-rose-500/[0.05] text-rose-200"
              }`}
            >
              {connectNotice.ok ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-400" />
              ) : (
                <XCircle className="w-4 h-4 text-rose-400" />
              )}
              <span>{connectNotice.text}</span>
            </div>
          )}

          {syncResults.length > 0 && (
            <div
              className={`rounded-xl border p-4 ${
                failedResults.length > 0
                  ? "border-rose-500/20 bg-rose-500/[0.05]"
                  : "border-emerald-500/20 bg-emerald-500/[0.05]"
              }`}
            >
              <div className="flex items-center gap-2 text-[13px] font-medium">
                {failedResults.length > 0 ? (
                  <XCircle className="w-4 h-4 text-rose-400" />
                ) : (
                  <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                )}
                <span className={failedResults.length > 0 ? "text-rose-200" : "text-emerald-200"}>
                  Sync finished: {syncResults.length - failedResults.length} succeeded,{" "}
                  {failedResults.length} failed
                </span>
              </div>
              {failedResults.length > 0 && (
                <div className="mt-3 space-y-2">
                  {failedResults.map((result) => (
                    <div
                      key={result.slug}
                      className="rounded-lg border border-rose-500/15 bg-black/20 px-3 py-2 text-[12px]"
                    >
                      <span className="font-mono text-rose-300">{result.slug}</span>
                      <span className="text-rose-300/70">
                        {" — "}
                        {result.message || result.error || "Sync failed without an error message."}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {loading ? (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
              {[0, 1, 2, 3, 4, 5].map((item) => (
                <div
                  key={item}
                  className="h-52 rounded-xl border border-white/[0.06] bg-[#0a0a0a] animate-pulse"
                />
              ))}
            </div>
          ) : filtered.length === 0 ? (
            <div className="rounded-xl border border-dashed border-white/[0.12] bg-[#0a0a0a] p-12 text-center">
              <Boxes className="w-8 h-8 text-gray-600 mx-auto" />
              <p className="mt-4 text-[14px] font-medium text-gray-300">
                No toolkits match this view
              </p>
              <p className="mt-1 text-[12px] text-gray-500">
                The engine catalog has no registered toolkits for this domain yet.
              </p>
            </div>
          ) : (
            grouped.map(([domainName, items]) => (
              <section key={domainName} className="space-y-3">
                <div className="flex items-center gap-2">
                  <h2 className="text-[12px] font-semibold uppercase tracking-[0.14em] text-gray-500">
                    {domainName}
                  </h2>
                  <span className="text-[11px] text-gray-600">{items.length}</span>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
                  {items.map((toolkit) => {
                    const connection = connectionMeta(connections[toolkit.slug]);
                    const ConnectionIcon = connection.icon;
                    const isSelected = selected.includes(toolkit.slug);
                    return (
                      <article
                        key={toolkit.slug}
                        className={`rounded-xl border bg-[#0a0a0a] p-5 transition-colors ${
                          isSelected
                            ? "border-white/25 shadow-[0_0_0_1px_rgba(255,255,255,0.04)]"
                            : "border-white/[0.08] hover:border-white/[0.16]"
                        }`}
                      >
                        <div className="flex items-start justify-between gap-3">
                          <label className="flex items-start gap-3 cursor-pointer min-w-0">
                            <input
                              type="checkbox"
                              checked={isSelected}
                              onChange={() => toggleToolkit(toolkit.slug)}
                              className="mt-1 h-4 w-4 rounded border-white/20 bg-[#111] accent-white"
                            />
                            <span className="min-w-0">
                              <span className="block text-[14px] font-semibold text-white truncate">
                                {toolkit.name}
                              </span>
                              <span className="block font-mono text-[11px] text-gray-500 mt-0.5 truncate">
                                {toolkit.slug}
                              </span>
                            </span>
                          </label>
                          <span
                            className={`shrink-0 rounded-md border px-2 py-1 text-[10px] font-medium ${
                              toolkit.is_enabled
                                ? "border-emerald-500/20 bg-emerald-500/10 text-emerald-300"
                                : "border-white/[0.08] bg-white/[0.03] text-gray-500"
                            }`}
                          >
                            {toolkit.is_enabled ? "Enabled" : "Disabled"}
                          </span>
                        </div>

                        {toolkit.description && (
                          <p className="mt-3 text-[12px] leading-relaxed text-gray-500 line-clamp-2">
                            {toolkit.description}
                          </p>
                        )}

                        <div className="mt-4 flex flex-wrap gap-1.5">
                          {domainsOf(toolkit).map((value) => (
                            <span
                              key={value}
                              className="rounded-md border border-white/[0.08] bg-white/[0.04] px-2 py-0.5 text-[10px] text-gray-400"
                            >
                              {value}
                            </span>
                          ))}
                        </div>

                        <div className="mt-4 grid grid-cols-2 gap-2 text-[11px]">
                          <div className="rounded-lg border border-white/[0.06] bg-black/30 p-2.5">
                            <p className="text-gray-500">Tools</p>
                            <p className="mt-1 text-[15px] font-semibold text-gray-200">
                              {toolkit.tool_count}
                            </p>
                          </div>
                          <div className="rounded-lg border border-white/[0.06] bg-black/30 p-2.5">
                            <p className="text-gray-500">Sync</p>
                            <span
                              className={`mt-1 inline-flex rounded-md border px-2 py-0.5 text-[10px] font-medium ${syncMeta(
                                toolkit.sync_status,
                              )}`}
                            >
                              {toolkit.sync_status}
                            </span>
                          </div>
                        </div>

                        <div
                          className={`mt-3 flex items-start gap-2 rounded-lg border p-2.5 text-[11px] ${connection.className}`}
                          title={connection.message}
                        >
                          <ConnectionIcon className="w-3.5 h-3.5 mt-0.5 shrink-0" />
                          <span>{connection.label}</span>
                        </div>

                        {connections[toolkit.slug]?.connected ? (
                          <button
                            type="button"
                            onClick={() => disconnectToolkit(toolkit.slug)}
                            disabled={connectingSlug !== ""}
                            className="mt-2 w-full rounded-lg border border-white/[0.08] bg-transparent px-3 py-1.5 text-[11px] text-gray-400 transition-colors hover:border-rose-500/30 hover:text-rose-300 disabled:opacity-50"
                          >
                            {connectingSlug === toolkit.slug ? "Disconnecting…" : "Disconnect"}
                          </button>
                        ) : (
                          <button
                            type="button"
                            onClick={() => connectToolkit(toolkit.slug)}
                            disabled={connectingSlug !== ""}
                            className="mt-2 flex w-full items-center justify-center gap-1.5 rounded-lg bg-white px-3 py-1.5 text-[12px] font-medium text-black transition-colors hover:bg-gray-200 disabled:opacity-50"
                          >
                            {connectingSlug === toolkit.slug ? (
                              <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            ) : (
                              <PlugZap className="w-3.5 h-3.5" />
                            )}
                            {connectingSlug === toolkit.slug ? "Opening sign-in…" : `Connect ${toolkit.name}`}
                          </button>
                        )}

                        <p className="mt-3 flex items-center gap-1.5 text-[10px] text-gray-600">
                          <Clock3 className="w-3 h-3" />
                          {formatTimestamp(toolkit.last_synced_at)}
                        </p>
                      </article>
                    );
                  })}
                </div>
              </section>
            ))
          )}

          <p className="text-[11px] text-gray-600">
            Catalog records come from the engine API. No fallback or mock tools are
            presented as live Composio executions.
          </p>
        </div>
      </div>
    </div>
  );
}
