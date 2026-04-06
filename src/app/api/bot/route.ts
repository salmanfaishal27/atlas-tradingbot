import fs from "node:fs/promises";
import path from "node:path";
import { NextRequest, NextResponse } from "next/server";

const workerUrl = "http://localhost:3000/api/bot/worker";

const dataDir = path.join(process.cwd(), "data");
const stateFile = path.join(dataDir, "bot-state.json");

const defaultState = {
  running: false,
  mode: "demo-live",
  strategyMode: "atlas_aggressive_live",
  fallbackStrategyMode: "conservative",
  autoUltraOverlap: true,
  updatedAt: new Date().toISOString(),
};

async function ensureStateFile() {
  await fs.mkdir(dataDir, { recursive: true });
  try {
    await fs.access(stateFile);
  } catch {
    await fs.writeFile(stateFile, JSON.stringify(defaultState, null, 2), "utf8");
  }
}

async function readState() {
  await ensureStateFile();
  const raw = await fs.readFile(stateFile, "utf8");
  return JSON.parse(raw);
}

async function writeState(state: { running: boolean; mode: string; strategyMode?: string; fallbackStrategyMode?: string; autoUltraOverlap?: boolean; updatedAt: string }) {
  await ensureStateFile();
  await fs.writeFile(stateFile, JSON.stringify(state, null, 2), "utf8");
}

export async function GET() {
  const state = await readState();
  return NextResponse.json({ ok: true, ...state });
}

export async function POST(req: NextRequest) {
  try {
    const body = await req.json();
    const action = body?.action;
    const current = await readState();

    const requestedStrategyMode = body?.strategyMode;
    const requestedFallbackStrategyMode = body?.fallbackStrategyMode;
    const requestedAutoUltraOverlap = body?.autoUltraOverlap;

    const nextState = {
      ...current,
      running: action === "start",
      mode: current.mode ?? "demo-live",
      strategyMode: requestedStrategyMode ?? current.strategyMode ?? "atlas_aggressive_live",
      fallbackStrategyMode: requestedFallbackStrategyMode ?? current.fallbackStrategyMode ?? "conservative",
      autoUltraOverlap: requestedAutoUltraOverlap ?? current.autoUltraOverlap ?? true,
      updatedAt: new Date().toISOString(),
    };

    if (action !== "start" && action !== "stop") {
      return NextResponse.json(
        { ok: false, error: "Invalid action. Use 'start' or 'stop'." },
        { status: 400 },
      );
    }

    await writeState(nextState);

    try {
      if (action === "start") {
        await fetch(workerUrl, { method: "POST" });
      } else if (action === "stop") {
        await fetch(workerUrl, { method: "DELETE" });
      }
    } catch {
      // Worker control best-effort; state file remains source of truth.
    }

    return NextResponse.json({ ok: true, ...nextState });
  } catch (error) {
    const message = error instanceof Error ? error.message : "Unknown bot state error";
    return NextResponse.json({ ok: false, error: message }, { status: 500 });
  }
}
