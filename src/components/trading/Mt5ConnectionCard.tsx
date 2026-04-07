"use client";

import React, { useEffect, useState } from "react";

type Mt5Response = {
  ok: boolean;
  connected?: boolean;
  account?: {
    login?: number;
    server?: string;
    balance?: number;
    equity?: number;
    leverage?: number;
    currency?: string;
  };
  terminal?: {
    company?: string;
    name?: string;
    connected?: boolean;
    trade_allowed?: boolean;
    tradeapi_disabled?: boolean;
    path?: string;
  };
  error?: string;
};

export default function Mt5ConnectionCard() {
  const [data, setData] = useState<Mt5Response | null>(null);
  const [loading, setLoading] = useState(true);

  async function loadStatus() {
    try {
      setLoading(true);
      const res = await fetch("/api/mt5");
      const json = (await res.json()) as Mt5Response;
      setData(json);
    } catch {
      setData({ ok: false, error: "Failed to query MT5 bridge" });
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadStatus();
  }, []);

  return (
    <div className="rounded-3xl border border-white/10 bg-white/[0.03] p-6 shadow-theme-lg">
      <div className="mb-5 flex items-center justify-between gap-4">
        <div>
          <p className="text-sm uppercase tracking-[0.24em] text-gray-500">MetaTrader 5</p>
          <h3 className="mt-2 text-xl font-semibold text-white">Broker bridge status</h3>
        </div>
        <button
          onClick={loadStatus}
          className="rounded-xl border border-white/10 bg-black/20 px-4 py-2 text-sm text-gray-300 transition hover:bg-white/[0.05]"
        >
          Refresh
        </button>
      </div>

      {loading ? (
        <p className="text-sm text-gray-400">Checking MT5 connection...</p>
      ) : data?.ok && data.connected ? (
        <div className="space-y-4">
          <div className="rounded-2xl border border-emerald-500/20 bg-emerald-500/10 p-4 text-emerald-300">
            Connected to demo environment
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4 text-sm text-gray-300">
              <p className="text-gray-500">Account</p>
              <p className="mt-2 text-white">{data.account?.login ?? "-"}</p>
              <p className="mt-1 text-gray-400">{data.account?.server ?? "-"}</p>
            </div>
            <div className="rounded-2xl border border-white/8 bg-black/20 p-4 text-sm text-gray-300">
              <p className="text-gray-500">Balance / Equity</p>
              <p className="mt-2 text-white">
                {data.account?.balance ?? "-"} / {data.account?.equity ?? "-"} {data.account?.currency ?? ""}
              </p>
              <p className="mt-1 text-gray-400">Leverage: {data.account?.leverage ?? "-"}</p>
            </div>
          </div>
          <div className="rounded-2xl border border-white/8 bg-black/20 p-4 text-sm text-gray-300">
            <p className="text-gray-500">Terminal</p>
            <p className="mt-2 text-white">{data.terminal?.name ?? "MT5"}</p>
            <p className="mt-1 text-gray-400">{data.terminal?.company ?? "-"}</p>
            <p className="mt-1 text-gray-400">Trading allowed: {String(data.terminal?.trade_allowed ?? false)}</p>
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          <div className="rounded-2xl border border-amber-500/20 bg-amber-500/10 p-4 text-amber-300">
            MT5 belum terhubung. Pastikan terminal MetaTrader 5 sedang terbuka dan login ke akun demo.
          </div>
          <p className="text-sm leading-6 text-gray-400">
            Detail: {data?.error ?? "Bridge belum mendapat info terminal/account."}
          </p>
        </div>
      )}
    </div>
  );
}
