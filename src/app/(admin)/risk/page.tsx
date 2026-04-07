import type { Metadata } from "next";
import React from "react";

export const metadata: Metadata = {
  title: "Risk | ATLAS",
  description: "Risk management overview for the trading bot.",
};

const rules = [
  "Maksimum risiko ideal per trade 1–3%.",
  "Stop loss wajib aktif di setiap order.",
  "Hard cap absolut 5% per trade, tidak boleh dilampaui.",
  "Pause trading setelah rangkaian loss atau drawdown berlebih.",
  "Gunakan akun demo sampai flow live stabil dan tervalidasi.",
];

export default function RiskPage() {
  return (
    <div className="space-y-6">
      <div className="rounded-3xl border border-error-500/20 bg-error-500/10 p-6">
        <p className="text-sm uppercase tracking-[0.24em] text-error-300">Risk Guard</p>
        <h1 className="mt-2 text-3xl font-semibold text-white">Capital protection rules</h1>
        <p className="mt-3 max-w-2xl text-sm leading-6 text-gray-200">
          Semua automasi tetap harus tunduk pada kontrol risiko. Ini penting terutama saat menjalankan mode live di akun demo.
        </p>
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        {rules.map((rule) => (
          <div key={rule} className="rounded-3xl border border-white/10 bg-white/[0.03] p-5 text-sm leading-6 text-gray-300">
            {rule}
          </div>
        ))}
      </div>
    </div>
  );
}
