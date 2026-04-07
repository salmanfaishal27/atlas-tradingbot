import type { Metadata } from "next";
import React from "react";
import TradesBoard from "@/components/trading/TradesBoard";

export const metadata: Metadata = {
  title: "Trades | ATLAS",
  description: "Trade execution overview.",
};

export default function TradesPage() {
  return <TradesBoard />;
}
