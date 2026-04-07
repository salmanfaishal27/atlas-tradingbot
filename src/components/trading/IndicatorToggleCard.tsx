"use client";

import React from "react";
import Switch from "@/components/form/switch/Switch";

interface IndicatorToggleCardProps {
  title: string;
  description: string;
  status: string;
  defaultEnabled?: boolean;
  tag?: string;
  onToggle?: (enabled: boolean) => void;
}

export default function IndicatorToggleCard({
  title,
  description,
  status,
  defaultEnabled = false,
  tag,
  onToggle,
}: IndicatorToggleCardProps) {
  return (
    <div className="rounded-3xl border border-white/10 bg-white/[0.03] p-5 shadow-theme-lg">
      <div className="mb-4 flex items-start justify-between gap-4">
        <div>
          <div className="mb-2 flex items-center gap-2">
            <h3 className="text-lg font-semibold text-white">{title}</h3>
            {tag && (
              <span className="rounded-full border border-brand-500/20 bg-brand-500/10 px-2.5 py-1 text-[11px] uppercase tracking-[0.2em] text-brand-300">
                {tag}
              </span>
            )}
          </div>
          <p className="text-sm leading-6 text-gray-400">{description}</p>
        </div>
      </div>

      <div className="flex items-center justify-between gap-4 rounded-2xl border border-white/8 bg-black/20 px-4 py-3">
        <div>
          <p className="text-xs uppercase tracking-[0.24em] text-gray-500">Status</p>
          <p className="mt-1 text-sm font-medium text-gray-200">{status}</p>
        </div>
        <Switch
          label=""
          defaultChecked={defaultEnabled}
          onChange={onToggle}
          color="blue"
        />
      </div>
    </div>
  );
}
