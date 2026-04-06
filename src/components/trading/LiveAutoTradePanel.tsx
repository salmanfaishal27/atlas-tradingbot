"use client";

import React, { useEffect, useState } from "react";

type WorkerStatus = {
  ok: boolean;
  worker?: {
    status?: string;
    message?: string;
    updatedAt?: string;
    extra?: {
      connected?: boolean;
      terminal?: { connected?: boolean; trade_allowed?: boolean };
      symbol?: { name?: string; bid?: number; ask?: number; time?: number };
      positions?: { openCount?: number; managed?: Record<string, { breakevenDone?: boolean; partialDone?: boolean; trailingActive?: boolean }> };
      sniper?: {
        decision?: string;
        bias?: string;
        reason?: string;
        ok?: boolean;
        strategy?: string;
        scores?: { buy_score?: number; sell_score?: number; confidence?: string };
        filters?: { atr_points?: number; spread_ok?: boolean; volatility_ok?: boolean; min_score_to_trade?: number };
        protection?: { news?: { hardBlock?: boolean; softWarning?: boolean; reason?: string } };
      };
      trade?: { attempted?: boolean; blockReason?: string; managementEvents?: { action?: string }[] };
      strategyConfig?: { primary?: string; fallback?: string; fallbackUsed?: boolean; activeMode?: string; signalMode?: string; executionMode?: string };
    };
  } | null;
};

function getReadableStatus(worker: WorkerStatus["worker"]) {
  const extra = worker?.extra;
  const sniper = extra?.sniper;
  const symbol = extra?.symbol;

  if (!extra?.connected || extra?.terminal?.connected === false) {
    return { label: "DATA ERROR", tone: "error", description: "MT5 atau broker feed tidak tersambung." };
  }

  if (!symbol?.bid || !symbol?.ask || !symbol?.time) {
    return { label: "MARKET CLOSED / NO TICK", tone: "warning", description: "Tick bid/ask belum tersedia, kemungkinan market sedang tutup atau feed belum aktif." };
  }

  const tickAgeSeconds = Math.max(0, Math.floor(Date.now() / 1000) - symbol.time);
  if (tickAgeSeconds > 180) {
    return {
      label: "MARKET CLOSED / STALE TICK",
      tone: "warning",
      description: `Tick terakhir sudah lama (${tickAgeSeconds} detik), jadi market kemungkinan sedang tutup.`,
    };
  }

  if (!sniper?.ok) {
    return { label: "SIGNAL ERROR", tone: "error", description: "Evaluasi strategi gagal atau data candle tidak cukup." };
  }

  if (sniper?.decision === "BUY") {
    return { label: "BUY READY", tone: "success", description: sniper.reason ?? "Sinyal beli valid." };
  }

  if (sniper?.decision === "SELL") {
    return { label: "SELL READY", tone: "danger", description: sniper.reason ?? "Sinyal jual valid." };
  }

  return { label: "MARKET OPEN · NO SIGNAL", tone: "neutral", description: sniper?.reason ?? "Market terbuka, tapi belum ada setup valid." };
}

function badgeClass(tone: string) {
  switch (tone) {
    case "success":
      return "border-emerald-500/20 bg-emerald-500/10 text-emerald-300";
    case "danger":
      return "border-error-500/20 bg-error-500/10 text-error-300";
    case "warning":
      return "border-amber-500/20 bg-amber-500/10 text-amber-300";
    case "error":
      return "border-red-500/20 bg-red-500/10 text-red-300";
    default:
      return "border-white/10 bg-white/[0.04] text-gray-200";
  }
}

export default function LiveAutoTradePanel() {
  const [status, setStatus] = useState<WorkerStatus | null>(null);
  const [loading, setLoading] = useState(true);

  async function loadData() {
    try {
      setLoading(true);
      const statusRes = await fetch("/api/bot/worker", { cache: "no-store" });
      const statusJson = (await statusRes.json()) as WorkerStatus;
      setStatus(statusJson);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadData();
    const id = setInterval(loadData, 5000);
    return () => clearInterval(id);
  }, []);

  const worker = status?.worker;
  const sniper = worker?.extra?.sniper;
  const trade = worker?.extra?.trade;
  const positions = worker?.extra?.positions;
  const symbol = worker?.extra?.symbol;
  const readableStatus = getReadableStatus(worker);
  const managedCount = positions?.managed ? Object.keys(positions.managed).length : 0;
  const newsProtection = sniper?.protection?.news;
  const strategyConfig = worker?.extra?.strategyConfig;
  const buyScore = sniper?.scores?.buy_score ?? 0;
  const sellScore = sniper?.scores?.sell_score ?? 0;
  const currentScore = Math.max(buyScore, sellScore);
  const threshold = sniper?.filters?.min_score_to_trade ?? 0;
  const distanceToEntry = Math.max(0, threshold - currentScore);
  const nearEntry = currentScore >= 2 && currentScore < threshold;

  return (
    <div className="rounded-3xl border border-white/10 bg-white/[0.03] p-6 shadow-theme-lg">
      <div className="mb-5 flex items-center justify-between">
        <div>
          <p className="text-sm uppercase tracking-[0.24em] text-gray-500">Auto Trade Live</p>
          <h3 className="mt-2 text-xl font-semibold text-white">Worker decision panel</h3>
        </div>
        <button onClick={loadData} className="rounded-xl border border-white/10 bg-black/20 px-4 py-2 text-sm text-gray-300 hover:bg-white/[0.05]">Refresh</button>
      </div>

      <div className={`mb-5 rounded-2xl border px-4 py-4 ${badgeClass(readableStatus.tone)}`}>
        <div className="flex flex-col gap-2 md:flex-row md:items-center md:justify-between">
          <div>
            <p className="text-xs uppercase tracking-[0.24em] opacity-80">Live status</p>
            <h4 className="mt-1 text-lg font-semibold">{readableStatus.label}</h4>
          </div>
          <p className="max-w-2xl text-sm opacity-90">{readableStatus.description}</p>
        </div>
      </div>

      {loading ? (
        <p className="text-sm text-gray-400">Loading live worker status...</p>
      ) : (
        <>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4"><p className="text-sm text-gray-500">Decision</p><h4 className="mt-2 text-xl font-semibold text-white">{sniper?.decision ?? "-"}</h4></div>
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4"><p className="text-sm text-gray-500">Bias</p><h4 className="mt-2 text-xl font-semibold text-white">{sniper?.bias ?? "-"}</h4></div>
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4"><p className="text-sm text-gray-500">Open Positions</p><h4 className="mt-2 text-xl font-semibold text-white">{positions?.openCount ?? 0}</h4></div>
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4"><p className="text-sm text-gray-500">Symbol</p><h4 className="mt-2 text-xl font-semibold text-white">{symbol?.name ?? "-"}</h4></div>
          </div>

          <div className="mt-5 grid gap-4 md:grid-cols-2 xl:grid-cols-5">
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4"><p className="text-sm text-gray-500">Strategy</p><p className="mt-2 text-sm leading-6 text-gray-300">{sniper?.strategy ?? "-"}</p></div>
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4"><p className="text-sm text-gray-500">Buy Score</p><h4 className="mt-2 text-xl font-semibold text-white">{buyScore}</h4></div>
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4"><p className="text-sm text-gray-500">Sell Score</p><h4 className="mt-2 text-xl font-semibold text-white">{sellScore}</h4></div>
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4"><p className="text-sm text-gray-500">Threshold</p><h4 className="mt-2 text-xl font-semibold text-amber-300">{threshold}</h4></div>
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4"><p className="text-sm text-gray-500">Current Score</p><h4 className={`mt-2 text-xl font-semibold ${currentScore >= threshold ? "text-emerald-300" : nearEntry ? "text-amber-300" : "text-white"}`}>{currentScore}</h4><p className="mt-2 text-xs text-gray-400">{currentScore >= threshold ? "Ready to trigger" : nearEntry ? `Near entry · kurang ${distanceToEntry}` : "Belum dekat trigger"}</p></div>
          </div>

          <div className="mt-5 grid gap-4 md:grid-cols-2 xl:grid-cols-5">
            <div className={`rounded-2xl border p-4 ${currentScore >= threshold ? "border-emerald-500/20 bg-emerald-500/10" : nearEntry ? "border-amber-500/20 bg-amber-500/10" : "border-white/8 bg-black/20"}`}><p className="text-sm text-gray-500">Entry Readiness</p><h4 className="mt-2 text-xl font-semibold text-white">{currentScore >= threshold ? "READY" : nearEntry ? "NEAR ENTRY" : "WAIT"}</h4><p className="mt-2 text-sm leading-6 text-gray-300">{currentScore >= threshold ? "Score sudah memenuhi ambang entry." : nearEntry ? `Score ${currentScore}/${threshold}, tinggal sedikit lagi untuk entry.` : `Score ${currentScore}/${threshold}, market belum cukup kuat.`}</p></div>
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4"><p className="text-sm text-gray-500">Signal Mode</p><h4 className="mt-2 text-xl font-semibold text-white">{strategyConfig?.signalMode ?? strategyConfig?.primary ?? "-"}</h4></div>
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4"><p className="text-sm text-gray-500">Execution Fallback</p><h4 className="mt-2 text-xl font-semibold text-white">{strategyConfig?.fallback ?? "-"}</h4></div>
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4"><p className="text-sm text-gray-500">Execution Mode</p><h4 className="mt-2 text-xl font-semibold text-white">{strategyConfig?.executionMode ?? strategyConfig?.activeMode ?? "-"}</h4></div>
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4"><p className="text-sm text-gray-500">Fallback Used</p><h4 className="mt-2 text-xl font-semibold text-white">{strategyConfig?.fallbackUsed ? "YES" : "NO"}</h4></div>
          </div>

          <div className="mt-5 grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4"><p className="text-sm text-gray-500">Managed Positions</p><h4 className="mt-2 text-xl font-semibold text-white">{managedCount}</h4></div>
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4"><p className="text-sm text-gray-500">News Filter</p><h4 className="mt-2 text-xl font-semibold text-white">{newsProtection?.hardBlock ? "BLOCK" : newsProtection?.softWarning ? "CAUTION" : "CLEAR"}</h4></div>
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4"><p className="text-sm text-gray-500">Management Event</p><p className="mt-2 text-sm leading-6 text-gray-300">{trade?.managementEvents?.[0]?.action ?? "-"}</p></div>
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4"><p className="text-sm text-gray-500">News Reason</p><p className="mt-2 text-sm leading-6 text-gray-300">{newsProtection?.reason ?? "No active high-impact USD event nearby"}</p></div>
          </div>

          <div className="mt-5 grid gap-4 md:grid-cols-2">
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4">
              <p className="text-sm text-gray-500">Block Reason</p>
              <p className="mt-2 text-sm leading-6 text-gray-300">{trade?.blockReason ?? worker?.message ?? "-"}</p>
            </div>
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4">
              <p className="text-sm text-gray-500">Updated</p>
              <p className="mt-2 text-sm leading-6 text-gray-300">{worker?.updatedAt ? new Date(worker.updatedAt).toLocaleString() : "-"}</p>
              <p className="mt-2 text-sm text-gray-400">Bid: {symbol?.bid ?? "-"} · Ask: {symbol?.ask ?? "-"}</p>
              <p className="mt-2 text-sm text-gray-400">ATR: {sniper?.filters?.atr_points ?? "-"} pts · Spread OK: {sniper?.filters?.spread_ok ? "Yes" : "No"} · Volatility OK: {sniper?.filters?.volatility_ok ? "Yes" : "No"}</p>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
