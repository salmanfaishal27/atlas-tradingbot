"use client";

import React, { useEffect, useState } from "react";

type BotState = {
  ok: boolean;
  running: boolean;
  mode?: string;
  strategyMode?: string;
  fallbackStrategyMode?: string;
  autoUltraOverlap?: boolean;
  updatedAt?: string;
  error?: string;
};

type WorkerStatus = {
  ok: boolean;
  worker?: {
    status?: string;
    message?: string;
    updatedAt?: string;
    pid?: number;
    extra?: {
      sniper?: {
        decision?: string;
        reason?: string;
      };
      trade?: {
        attempted?: boolean;
        blockReason?: string | null;
        result?: {
          ok?: boolean;
          error?: string;
        } | null;
      };
    };
  } | null;
};

export default function BotControlCard() {
  const [state, setState] = useState<BotState | null>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [worker, setWorker] = useState<WorkerStatus | null>(null);

  async function loadState() {
    try {
      setLoading(true);
      const res = await fetch("/api/bot", { cache: "no-store" });
      const json = (await res.json()) as BotState;
      setState(json);

      const workerRes = await fetch("/api/bot/worker", { cache: "no-store" });
      const workerJson = (await workerRes.json()) as WorkerStatus;
      setWorker(workerJson);
    } catch {
      setState({ ok: false, running: false, error: "Failed to load bot status" });
    } finally {
      setLoading(false);
    }
  }

  async function sendAction(action: "start" | "stop") {
    try {
      setSubmitting(true);
      const res = await fetch("/api/bot", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action }),
      });
      const json = (await res.json()) as BotState;
      setState(json);
      await loadState();
    } catch {
      setState({ ok: false, running: false, error: `Failed to ${action} bot` });
    } finally {
      setSubmitting(false);
    }
  }

  useEffect(() => {
    loadState();
  }, []);

  const isRunning = Boolean(state?.running);
  const activeStrategy = state?.strategyMode ?? "atlas_aggressive_live";
  const finalDecision = worker?.worker?.extra?.sniper?.decision ?? "-";
  const tradeAttempted = Boolean(worker?.worker?.extra?.trade?.attempted);
  const tradeBlockedBy = worker?.worker?.extra?.trade?.blockReason ?? null;
  const tradeResultOk = worker?.worker?.extra?.trade?.result?.ok;
  const finalStatusLabel = !isRunning
    ? "Bot stopped"
    : tradeResultOk
      ? "Order filled"
      : tradeAttempted
        ? `Order attempted · ${finalDecision}`
        : finalDecision === "NO_TRADE"
          ? `No trade${tradeBlockedBy ? ` · ${tradeBlockedBy}` : ""}`
          : finalDecision === "BUY" || finalDecision === "SELL"
            ? `Signal ready · ${finalDecision}${tradeBlockedBy ? ` · ${tradeBlockedBy}` : ""}`
            : worker?.worker?.message ?? "Running";

  return (
    <div className="rounded-3xl border border-white/10 bg-white/[0.03] p-6 shadow-theme-lg">
      <div className="mb-5 flex items-center justify-between gap-4">
        <div>
          <p className="text-sm uppercase tracking-[0.24em] text-gray-500">Bot Control</p>
          <h3 className="mt-2 text-xl font-semibold text-white">Start / stop engine</h3>
        </div>
        <button
          onClick={loadState}
          className="rounded-xl border border-white/10 bg-black/20 px-4 py-2 text-sm text-gray-300 transition hover:bg-white/[0.05]"
        >
          Refresh
        </button>
      </div>

      <div className={`mb-5 rounded-2xl border p-4 ${isRunning ? "border-emerald-500/20 bg-emerald-500/10 text-emerald-300" : "border-gray-700 bg-black/20 text-gray-300"}`}>
        {loading ? "Checking bot status..." : isRunning ? "Bot sedang berjalan" : "Bot sedang berhenti"}
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <button
          onClick={() => sendAction("start")}
          disabled={submitting || isRunning}
          className="rounded-2xl border border-emerald-500/20 bg-emerald-500/10 px-5 py-3 text-sm font-medium text-emerald-300 transition hover:bg-emerald-500/15 disabled:cursor-not-allowed disabled:opacity-50"
        >
          Start Bot
        </button>
        <button
          onClick={() => sendAction("stop")}
          disabled={submitting || !isRunning}
          className="rounded-2xl border border-error-500/20 bg-error-500/10 px-5 py-3 text-sm font-medium text-error-300 transition hover:bg-error-500/15 disabled:cursor-not-allowed disabled:opacity-50"
        >
          Stop Bot
        </button>
      </div>

      <div className="mt-5 rounded-2xl border border-white/8 bg-black/20 p-4 text-sm text-gray-400">
        <p>Mode: {state?.mode ?? "demo-live"}</p>
        <p className="mt-1">Active strategy: {activeStrategy}</p>
        <p className="mt-1">Bot state updated: {state?.updatedAt ? new Date(state.updatedAt).toLocaleString() : "-"}</p>
        <p className="mt-1">Worker status: {worker?.worker?.status ?? "not started"}</p>
        <p className="mt-1">Final decision: {finalDecision}</p>
        <p className="mt-1">UI status: {finalStatusLabel}</p>
        <p className="mt-1">Worker message: {worker?.worker?.message ?? "-"}</p>
        {tradeBlockedBy && <p className="mt-1">Block reason: {tradeBlockedBy}</p>}
        <p className="mt-1">Worker updated: {worker?.worker?.updatedAt ? new Date(worker.worker.updatedAt).toLocaleString() : "-"}</p>
        {state?.error && <p className="mt-2 text-error-300">{state.error}</p>}
      </div>

    </div>
  );
}
