"use client";

import React, { useEffect, useState } from "react";

type LogEntry = {
  time: string;
  type: string;
  message: string;
  extra?: {
    threshold?: number;
    buyScore?: number;
    sellScore?: number;
    strategyMode?: string;
  };
};

export default function RecentBotLogs() {
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [loading, setLoading] = useState(true);

  async function loadLogs() {
    try {
      setLoading(true);
      const res = await fetch("/api/bot/logs", { cache: "no-store" });
      const json = (await res.json()) as { ok: boolean; logs: LogEntry[] };
      setLogs(json.logs ?? []);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadLogs();
    const id = setInterval(loadLogs, 5000);
    return () => clearInterval(id);
  }, []);

  return (
    <div className="rounded-3xl border border-white/10 bg-white/[0.03] p-6 shadow-theme-lg">
      <div className="flex items-center justify-between gap-4">
        <div>
          <p className="text-sm uppercase tracking-[0.24em] text-gray-500">Recent Bot Logs</p>
          <h3 className="mt-2 text-xl font-semibold text-white">Live activity feed</h3>
        </div>
        <button onClick={loadLogs} className="rounded-xl border border-white/10 bg-black/20 px-4 py-2 text-sm text-gray-300 hover:bg-white/[0.05]">Refresh</button>
      </div>

      <div className="mt-5 space-y-3">
        {loading ? (
          <p className="text-sm text-gray-400">Loading logs...</p>
        ) : logs.length === 0 ? (
          <p className="text-sm text-gray-400">No logs yet.</p>
        ) : (
          logs.slice(0, 12).map((log, index) => (
            <div key={`${log.time}-${index}`} className="rounded-2xl border border-white/8 bg-black/20 p-4">
              <div className="flex items-center justify-between gap-3">
                <span className="text-sm font-medium text-white">{log.message}</span>
                <span className="text-xs uppercase tracking-[0.2em] text-gray-500">{log.type}</span>
              </div>
              <p className="mt-2 text-sm text-gray-400">{new Date(log.time).toLocaleString()}</p>
              {log.type === "near_entry" ? (
                <p className="mt-2 text-xs text-amber-300">
                  Threshold {log.extra?.threshold ?? "-"} · Buy {log.extra?.buyScore ?? "-"} · Sell {log.extra?.sellScore ?? "-"} · {log.extra?.strategyMode ?? "-"}
                </p>
              ) : null}
            </div>
          ))
        )}
      </div>
    </div>
  );
}
