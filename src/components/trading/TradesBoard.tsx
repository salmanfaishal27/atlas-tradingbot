"use client";

import React, { useEffect, useState } from "react";

type Position = {
  ticket: number;
  symbol: string;
  type: number;
  volume: number;
  price_open: number;
  sl: number;
  tp: number;
  profit: number;
  time: number;
};

type Order = {
  ticket: number;
  symbol: string;
  type: number;
  volume_initial: number;
  price_open: number;
  sl: number;
  tp: number;
  state: number;
  time_setup: number;
};

type Deal = {
  ticket: number;
  symbol: string;
  type: number;
  volume: number;
  price: number;
  profit: number;
  time: number;
  position_id?: number;
  entry?: number;
};

type TradesResponse = {
  ok: boolean;
  positions?: Position[];
  orders?: Order[];
  deals?: Deal[];
  error?: string;
};

function fmtTime(value?: number) {
  if (!value) return "-";
  return new Date(value * 1000).toLocaleString();
}

function dealDirection(type: number) {
  return type === 0 ? "BUY" : "SELL";
}

function buildDealStatus(deals: Deal[] = [], positions: Position[] = []) {
  const openPositionIds = new Set(positions.map((row) => row.ticket));
  const grouped = new Map<number, Deal[]>();

  for (const deal of deals) {
    const key = Number(deal.position_id ?? deal.ticket);
    if (!grouped.has(key)) grouped.set(key, []);
    grouped.get(key)?.push(deal);
  }

  const statusMap = new Map<number, string>();
  for (const [positionId, rows] of grouped.entries()) {
    const sorted = rows.slice().sort((a, b) => a.time - b.time);
    const hasEntryIn = sorted.some((row) => row.entry === 0);
    const hasEntryOut = sorted.some((row) => row.entry === 1);

    let status = "OPEN";
    if (openPositionIds.has(positionId)) {
      status = hasEntryOut ? "PARTIAL / OPEN" : "OPEN";
    } else if (hasEntryIn && hasEntryOut) {
      status = "CLOSED";
    } else if (hasEntryOut) {
      status = "PARTIAL";
    }

    for (const row of rows) {
      statusMap.set(row.ticket, status);
    }
  }

  return statusMap;
}

export default function TradesBoard() {
  const [data, setData] = useState<TradesResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyTicket, setBusyTicket] = useState<string | null>(null);

  async function loadTrades() {
    try {
      setLoading(true);
      const res = await fetch("/api/trades", { cache: "no-store" });
      const json = (await res.json()) as TradesResponse;
      setData(json);
    } catch {
      setData({ ok: false, error: "Failed to load trades data" });
    } finally {
      setLoading(false);
    }
  }

  async function handleAction(action: "close" | "cancel", ticket: number) {
    try {
      setBusyTicket(String(ticket));
      await fetch("/api/trades", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, ticket }),
      });
      await loadTrades();
    } finally {
      setBusyTicket(null);
    }
  }

  useEffect(() => {
    loadTrades();
  }, []);

  const dealStatusMap = buildDealStatus(data?.deals ?? [], data?.positions ?? []);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-sm uppercase tracking-[0.24em] text-gray-500">Trades</p>
          <h1 className="mt-2 text-3xl font-semibold text-white">Execution center</h1>
        </div>
        <button
          onClick={loadTrades}
          className="rounded-xl border border-white/10 bg-black/20 px-4 py-2 text-sm text-gray-300 transition hover:bg-white/[0.05]"
        >
          Refresh
        </button>
      </div>

      {loading ? (
        <div className="rounded-3xl border border-white/10 bg-white/[0.03] p-6 text-gray-400">Loading trades...</div>
      ) : data?.error ? (
        <div className="rounded-3xl border border-error-500/20 bg-error-500/10 p-6 text-error-300">{data.error}</div>
      ) : null}

      <section className="grid gap-4 md:grid-cols-4">
        <div className="rounded-3xl border border-white/10 bg-white/[0.03] p-5"><p className="text-sm text-gray-400">Open Positions</p><h3 className="mt-3 text-2xl font-semibold text-white">{data?.positions?.length ?? 0}</h3></div>
        <div className="rounded-3xl border border-white/10 bg-white/[0.03] p-5"><p className="text-sm text-gray-400">Pending Orders</p><h3 className="mt-3 text-2xl font-semibold text-white">{data?.orders?.length ?? 0}</h3></div>
        <div className="rounded-3xl border border-white/10 bg-white/[0.03] p-5"><p className="text-sm text-gray-400">Trade History</p><h3 className="mt-3 text-2xl font-semibold text-white">{data?.deals?.length ?? 0}</h3></div>
        <div className="rounded-3xl border border-white/10 bg-white/[0.03] p-5"><p className="text-sm text-gray-400">Status</p><h3 className="mt-3 text-2xl font-semibold text-emerald-300">{data?.ok ? "Synced" : "Error"}</h3></div>
      </section>

      <section className="rounded-3xl border border-white/10 bg-white/[0.03] p-6">
        <h2 className="text-xl font-semibold text-white">Open Positions</h2>
        <div className="mt-5 space-y-3">
          {(data?.positions ?? []).length === 0 ? <p className="text-sm text-gray-400">No open positions.</p> : data?.positions?.map((row) => (
            <div key={row.ticket} className="grid grid-cols-8 gap-3 rounded-2xl border border-white/10 bg-black/20 p-4 text-sm text-gray-300">
              <span>{row.ticket}</span>
              <span>{row.symbol}</span>
              <span>{row.type === 0 ? "BUY" : "SELL"}</span>
              <span>{row.volume}</span>
              <span>{row.price_open}</span>
              <span>{row.profit}</span>
              <span>{fmtTime(row.time)}</span>
              <button onClick={() => handleAction("close", row.ticket)} disabled={busyTicket === String(row.ticket)} className="rounded-xl border border-error-500/20 bg-error-500/10 px-3 py-2 text-error-300 disabled:opacity-50">Close</button>
            </div>
          ))}
        </div>
      </section>

      <section className="rounded-3xl border border-white/10 bg-white/[0.03] p-6">
        <h2 className="text-xl font-semibold text-white">Pending Orders</h2>
        <div className="mt-5 space-y-3">
          {(data?.orders ?? []).length === 0 ? <p className="text-sm text-gray-400">No pending orders.</p> : data?.orders?.map((row) => (
            <div key={row.ticket} className="grid grid-cols-8 gap-3 rounded-2xl border border-white/10 bg-black/20 p-4 text-sm text-gray-300">
              <span>{row.ticket}</span>
              <span>{row.symbol}</span>
              <span>{row.type}</span>
              <span>{row.volume_initial}</span>
              <span>{row.price_open}</span>
              <span>{row.sl}</span>
              <span>{fmtTime(row.time_setup)}</span>
              <button onClick={() => handleAction("cancel", row.ticket)} disabled={busyTicket === String(row.ticket)} className="rounded-xl border border-amber-500/20 bg-amber-500/10 px-3 py-2 text-amber-300 disabled:opacity-50">Cancel</button>
            </div>
          ))}
        </div>
      </section>

      <section className="rounded-3xl border border-white/10 bg-white/[0.03] p-6">
        <h2 className="text-xl font-semibold text-white">Trade History</h2>
        <div className="mt-5 space-y-3">
          {(data?.deals ?? []).length === 0 ? <p className="text-sm text-gray-400">No trade history.</p> : data?.deals?.slice().reverse().map((row) => {
            const status = dealStatusMap.get(row.ticket) ?? "-";
            return (
              <div key={row.ticket} className="grid grid-cols-8 gap-3 rounded-2xl border border-white/10 bg-black/20 p-4 text-sm text-gray-300">
                <span>{row.ticket}</span>
                <span>{row.symbol}</span>
                <span>{dealDirection(row.type)}</span>
                <span>{row.volume}</span>
                <span>{row.price}</span>
                <span className={status.includes("OPEN") ? "text-amber-300" : "text-sky-300"}>{status}</span>
                <span className={row.profit >= 0 ? "text-emerald-300" : "text-error-300"}>{row.profit}</span>
                <span>{fmtTime(row.time)}</span>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
