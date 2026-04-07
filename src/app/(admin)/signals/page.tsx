import type { Metadata } from "next";
import React from "react";
import TradingIndicatorsPanel from "@/components/trading/TradingIndicatorsPanel";

export const metadata: Metadata = {
  title: "Signals | ATLAS",
  description: "Signal indicators and activation controls.",
};

export default function SignalsPage() {
  return (
    <div className="space-y-6">
      <div className="rounded-3xl border border-white/10 bg-white/[0.03] p-6">
        <p className="text-sm uppercase tracking-[0.24em] text-gray-500">Signals</p>
        <h1 className="mt-2 text-3xl font-semibold text-white">Indicator controls</h1>
        <p className="mt-3 max-w-2xl text-sm leading-6 text-gray-400">
          Aktifkan atau nonaktifkan indikator trading yang menjadi engine untuk pembacaan setup XAUUSD.
        </p>
      </div>
      <TradingIndicatorsPanel />
    </div>
  );
}
