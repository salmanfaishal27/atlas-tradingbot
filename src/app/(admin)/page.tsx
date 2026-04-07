import type { Metadata } from "next";
import React from "react";
import Mt5ConnectionCard from "@/components/trading/Mt5ConnectionCard";
import TradingIndicatorsPanel from "@/components/trading/TradingIndicatorsPanel";
import BotControlCard from "@/components/trading/BotControlCard";
import LiveAutoTradePanel from "@/components/trading/LiveAutoTradePanel";
import RecentBotLogs from "@/components/trading/RecentBotLogs";

export const metadata: Metadata = {
  title: "ATLAS Trading Bot Dashboard",
  description: "Dark local dashboard for XAUUSD trading bot operations.",
};

const quickStats = [
  {
    label: "Trading Mode",
    value: "Demo Live",
    detail: "UI siap untuk running live di akun demo terlebih dulu.",
  },
  {
    label: "Symbol",
    value: "XAUUSDm",
    detail: "Fokus tunggal agar strategi dan eksekusi tetap disiplin.",
  },
  {
    label: "Scan Interval",
    value: "5 Minutes",
    detail: "Cocok untuk monitoring setup intraday London & New York.",
  },
  {
    label: "Risk Cap",
    value: "1–3%",
    detail: "Hard limit 5% per trade dengan stop loss wajib.",
  },
];

export default function TradingDashboard() {
  return (
    <div className="space-y-6">
      <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {quickStats.map((item) => (
          <div key={item.label} className="rounded-3xl border border-white/10 bg-white/[0.03] p-5">
            <p className="text-sm text-gray-400">{item.label}</p>
            <h3 className="mt-3 text-2xl font-semibold text-white">{item.value}</h3>
            <p className="mt-2 text-sm leading-6 text-gray-400">{item.detail}</p>
          </div>
        ))}
      </section>

      <section className="grid gap-6 xl:grid-cols-[1.1fr_0.9fr_0.9fr]">
        <div className="rounded-3xl border border-white/10 bg-[radial-gradient(circle_at_top_left,_rgba(70,95,255,0.18),_transparent_35%),linear-gradient(180deg,rgba(255,255,255,0.04),rgba(255,255,255,0.02))] p-6 shadow-theme-xl">
          <p className="text-sm uppercase tracking-[0.3em] text-brand-400">ATLAS Control</p>
          <h2 className="mt-3 text-3xl font-semibold text-white">Trading indicators & demo broker bridge</h2>
          <p className="mt-3 max-w-3xl text-sm leading-6 text-gray-300">
            Dashboard ini sekarang difokuskan untuk indikator berbentuk card dengan toggle on/off.
            Salah satu indikator utama adalah <strong>Sniper Entry</strong>, dan status koneksi ke MetaTrader 5
            ditampilkan langsung untuk kebutuhan akun demo live lokal.
          </p>

          <div className="mt-6 grid gap-4 md:grid-cols-3">
            <div className="rounded-2xl border border-emerald-500/20 bg-emerald-500/10 p-4">
              <p className="text-sm text-emerald-300">Execution target</p>
              <h3 className="mt-2 text-xl font-semibold text-white">Demo account first</h3>
            </div>
            <div className="rounded-2xl border border-brand-500/20 bg-brand-500/10 p-4">
              <p className="text-sm text-brand-300">Primary indicator</p>
              <h3 className="mt-2 text-xl font-semibold text-white">Sniper Entry</h3>
            </div>
            <div className="rounded-2xl border border-amber-500/20 bg-amber-500/10 p-4">
              <p className="text-sm text-amber-300">Connection type</p>
              <h3 className="mt-2 text-xl font-semibold text-white">Local MT5 bridge</h3>
            </div>
          </div>
        </div>

        <Mt5ConnectionCard />
        <BotControlCard />
      </section>

      <LiveAutoTradePanel />

      <TradingIndicatorsPanel />

      <RecentBotLogs />
    </div>
  );
}
