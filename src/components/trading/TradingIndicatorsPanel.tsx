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

type StrategyCard = {
  key: string;
  title: string;
  family: string;
  style: string;
  session: string;
  risk: string;
  useCase: string;
  description: string;
  source: string;
  maturity: "live-ready" | "research" | "experimental";
};

const STRATEGIES: StrategyCard[] = [
  {
    key: "khansaab_sniper_v1",
    title: "KhanSaab Sniper v1",
    family: "Trend + EMA Ribbon",
    style: "Signal entry + retest entry",
    session: "London / New York",
    risk: "Medium",
    useCase: "Trend continuation with confirmation",
    description:
      "Model hasil research dari KhanSaab V.02. Menggabungkan EMA 9/21, RSI, MACD proxy, ADX proxy, VWAP, dan retest entry. Saat ini kandidat terbaik dari hasil backtest internal.",
    source: "TradingView: Sniper Entry/Exit with SL&TP by KhanSaab V.02",
    maturity: "live-ready",
  },
  {
    key: "atlas_hybrid_guarded",
    title: "ATLAS Hybrid Guarded",
    family: "Aggressive + Trend Guard",
    style: "Fast entry with protection",
    session: "London / New York",
    risk: "Medium",
    useCase: "Entry cepat tapi lebih disiplin",
    description:
      "Gabungan mode aggressive dan trend guard. Threshold rendah, tapi trend alignment wajib dan low-confidence diblok. Cocok jika ingin entry aktif tapi tidak terlalu liar.",
    source: "Internal ATLAS research",
    maturity: "live-ready",
  },
  {
    key: "atlas_trend_guard",
    title: "SuperTrend Volume Guard",
    family: "Trend Confirmation",
    style: "Trend break validation",
    session: "London / New York",
    risk: "Medium-Low",
    useCase: "Filter trend break berkualitas",
    description:
      "Terinspirasi dari SuperTrend + Relative Volume. Fokus pada break yang lebih valid dengan konfirmasi momentum dan karakter volume/trend yang lebih sehat.",
    source: "TradingView: SuperTrend + Relative Volume (Kernel Optimized)",
    maturity: "research",
  },
  {
    key: "atlas_overlap_fast",
    title: "RSI Kernel Pivot",
    family: "Pivot / Reversal",
    style: "Fast pivot detection",
    session: "Overlap London-NY",
    risk: "Medium-High",
    useCase: "Momentum reversal / pivot cepat",
    description:
      "Terinspirasi dari RSI KDE pivot detection. Fokus pada kemungkinan pivot dan reversal saat momentum mulai berubah cepat, terutama saat overlap session.",
    source: "TradingView: RSI (Kernel Optimized) | Flux Charts",
    maturity: "experimental",
  },
  {
    key: "flash_scalp",
    title: "Boom Hunter Fast",
    family: "Fast Oscillator / Reversal",
    style: "Very fast scalp",
    session: "Overlap / impulse moves",
    risk: "High",
    useCase: "Quick reversal and short momentum bursts",
    description:
      "Terinspirasi dari Boom Hunter Pro dan pendekatan Ehlers/COG. Cocok untuk impuls cepat, tapi lebih sensitif noise sehingga harus dipakai hati-hati.",
    source: "TradingView: Boom Hunter Pro",
    maturity: "experimental",
  },
];

function maturityBadge(maturity: StrategyCard["maturity"]) {
  if (maturity === "live-ready") return "border-emerald-500/20 bg-emerald-500/10 text-emerald-300";
  if (maturity === "research") return "border-brand-500/20 bg-brand-500/10 text-brand-300";
  return "border-amber-500/20 bg-amber-500/10 text-amber-300";
}

export default function TradingIndicatorsPanel() {
  const [state, setState] = useState<BotState | null>(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState<string | null>(null);

  async function loadState() {
    try {
      setLoading(true);
      const res = await fetch("/api/bot", { cache: "no-store" });
      const json = (await res.json()) as BotState;
      setState(json);
    } catch {
      setState({ ok: false, running: false, error: "Failed to load strategy state" });
    } finally {
      setLoading(false);
    }
  }

  async function activateStrategy(strategyMode: string) {
    try {
      setSubmitting(strategyMode);
      await fetch("/api/bot", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          action: "start",
          strategyMode,
        }),
      });
      await loadState();
    } finally {
      setSubmitting(null);
    }
  }

  useEffect(() => {
    loadState();
  }, []);

  const activeStrategy = state?.strategyMode ?? "atlas_aggressive_live";

  return (
    <div className="space-y-6">
      <div className="rounded-3xl border border-white/10 bg-white/[0.03] p-6">
        <p className="text-sm uppercase tracking-[0.24em] text-gray-500">Strategy Panel</p>
        <h3 className="mt-2 text-xl font-semibold text-white">Manual strategy cards</h3>
        <p className="mt-3 max-w-3xl text-sm leading-6 text-gray-400">
          Panel ini berisi strategy yang bisa Anda aktifkan manual. Setiap card mewakili family strategy yang berasal dari riset web
          dan tuning internal, lengkap dengan karakter, sesi terbaik, risk profile, dan level kematangan implementasi.
        </p>
        <div className="mt-4 flex flex-wrap gap-3 text-sm text-gray-400">
          <span>Active strategy: <span className="text-white">{activeStrategy}</span></span>
          <span>•</span>
          <span>Bot: <span className={state?.running ? "text-emerald-300" : "text-gray-300"}>{state?.running ? "running" : "stopped"}</span></span>
          {loading && <><span>•</span><span>Loading...</span></>}
        </div>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        {STRATEGIES.map((strategy) => {
          const isActive = activeStrategy === strategy.key;
          return (
            <div
              key={strategy.key}
              className={`rounded-3xl border p-6 ${isActive ? "border-emerald-500/30 bg-emerald-500/10" : "border-white/10 bg-white/[0.03]"}`}
            >
              <div className="flex items-start justify-between gap-4">
                <div>
                  <p className="text-sm uppercase tracking-[0.22em] text-gray-500">{strategy.family}</p>
                  <h4 className="mt-2 text-2xl font-semibold text-white">{strategy.title}</h4>
                </div>
                <div className="flex flex-col items-end gap-2">
                  <span className={`rounded-full border px-3 py-1 text-xs font-medium ${maturityBadge(strategy.maturity)}`}>
                    {strategy.maturity}
                  </span>
                  <span className={`rounded-full px-3 py-1 text-xs font-medium ${isActive ? "bg-emerald-500/20 text-emerald-300" : "bg-white/5 text-gray-400"}`}>
                    {isActive ? "ACTIVE" : "INACTIVE"}
                  </span>
                </div>
              </div>

              <p className="mt-4 text-sm leading-6 text-gray-300">{strategy.description}</p>

              <div className="mt-5 grid gap-3 md:grid-cols-2">
                <div className="rounded-2xl border border-white/8 bg-black/20 p-4">
                  <p className="text-xs uppercase tracking-[0.18em] text-gray-500">Style</p>
                  <p className="mt-2 text-sm text-white">{strategy.style}</p>
                </div>
                <div className="rounded-2xl border border-white/8 bg-black/20 p-4">
                  <p className="text-xs uppercase tracking-[0.18em] text-gray-500">Best Session</p>
                  <p className="mt-2 text-sm text-white">{strategy.session}</p>
                </div>
                <div className="rounded-2xl border border-white/8 bg-black/20 p-4">
                  <p className="text-xs uppercase tracking-[0.18em] text-gray-500">Risk Profile</p>
                  <p className="mt-2 text-sm text-white">{strategy.risk}</p>
                </div>
                <div className="rounded-2xl border border-white/8 bg-black/20 p-4">
                  <p className="text-xs uppercase tracking-[0.18em] text-gray-500">Use Case</p>
                  <p className="mt-2 text-sm text-white">{strategy.useCase}</p>
                </div>
              </div>

              <div className="mt-5 rounded-2xl border border-white/8 bg-black/20 p-4">
                <p className="text-xs uppercase tracking-[0.18em] text-gray-500">Research Source</p>
                <p className="mt-2 text-sm text-gray-300">{strategy.source}</p>
              </div>

              <div className="mt-5 flex items-center justify-between gap-4">
                <div className="text-sm text-gray-400">
                  {isActive ? "Strategy ini sedang aktif di bot." : "Klik activate untuk menjadikan strategy ini sebagai mode aktif bot."}
                </div>
                <button
                  onClick={() => activateStrategy(strategy.key)}
                  disabled={submitting === strategy.key || isActive}
                  className="rounded-2xl border border-brand-500/20 bg-brand-500/10 px-5 py-3 text-sm font-medium text-brand-300 transition hover:bg-brand-500/15 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {isActive ? "Active" : submitting === strategy.key ? "Activating..." : "Activate"}
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
