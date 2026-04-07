import fs from "node:fs/promises";
import path from "node:path";
import { exec } from "node:child_process";
import { promisify } from "node:util";
import { NextResponse } from "next/server";

const execAsync = promisify(exec);
const dataDir = path.join(process.cwd(), "data");
const statusFile = path.join(dataDir, "worker-status.json");
const pidFile = path.join(dataDir, "bot-worker.pid");
const scriptPath = path.join(process.cwd(), "scripts", "bot_worker.py");

async function ensureDataDir() {
  await fs.mkdir(dataDir, { recursive: true });
}

export async function GET() {
  await ensureDataDir();
  try {
    const raw = await fs.readFile(statusFile, "utf8");
    return NextResponse.json({ ok: true, worker: JSON.parse(raw) });
  } catch {
    return NextResponse.json({ ok: true, worker: null });
  }
}

export async function POST() {
  await ensureDataDir();
  try {
    const runningPid = await fs.readFile(pidFile, "utf8").catch(() => "");
    if (runningPid.trim()) {
      return NextResponse.json({ ok: true, started: false, message: "Worker already registered", pid: runningPid.trim() });
    }

    const command = `Start-Process python -ArgumentList '"${scriptPath}"' -WindowStyle Hidden -PassThru | Select-Object -ExpandProperty Id`;
    const { stdout } = await execAsync(`powershell -NoProfile -Command "${command}"`, {
      cwd: process.cwd(),
      timeout: 15000,
    });

    const pid = stdout.trim();
    if (pid) {
      await fs.writeFile(pidFile, pid, "utf8");
    }

    return NextResponse.json({ ok: true, started: true, pid });
  } catch (error) {
    const message = error instanceof Error ? error.message : "Failed to start worker";
    return NextResponse.json({ ok: false, error: message }, { status: 500 });
  }
}

export async function DELETE() {
  await ensureDataDir();
  try {
    const pid = (await fs.readFile(pidFile, "utf8").catch(() => "")).trim();
    if (pid) {
      await execAsync(`taskkill /PID ${pid} /F`, { timeout: 10000 }).catch(() => null);
      await fs.rm(pidFile, { force: true });
    }
    return NextResponse.json({ ok: true, stopped: true });
  } catch (error) {
    const message = error instanceof Error ? error.message : "Failed to stop worker";
    return NextResponse.json({ ok: false, error: message }, { status: 500 });
  }
}
