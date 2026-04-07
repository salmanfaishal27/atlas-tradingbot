import { execFile } from "node:child_process";
import { promisify } from "node:util";
import path from "node:path";
import { NextResponse } from "next/server";

const execFileAsync = promisify(execFile);

export async function GET() {
  try {
    const scriptPath = path.join(process.cwd(), "scripts", "mt5_bridge.py");
    const { stdout, stderr } = await execFileAsync("python", [scriptPath], {
      cwd: process.cwd(),
      timeout: 15000,
    });

    if (stderr?.trim()) {
      return NextResponse.json({ ok: false, connected: false, error: stderr.trim() }, { status: 500 });
    }

    const text = stdout.trim();
    if (!text) {
      return NextResponse.json({ ok: false, connected: false, error: "MT5 bridge returned empty output" }, { status: 500 });
    }

    return NextResponse.json(JSON.parse(text));
  } catch (error) {
    const message = error instanceof Error ? error.message : "Unknown MT5 bridge error";
    return NextResponse.json({ ok: false, connected: false, error: message }, { status: 500 });
  }
}
