import { execFile } from "node:child_process";
import { promisify } from "node:util";
import path from "node:path";
import { NextRequest, NextResponse } from "next/server";

const execFileAsync = promisify(execFile);
const scriptPath = path.join(process.cwd(), "scripts", "mt5_trades.py");

export async function GET() {
  try {
    const { stdout, stderr } = await execFileAsync("python", [scriptPath, "snapshot"], {
      cwd: process.cwd(),
      timeout: 20000,
    });

    if (stderr?.trim()) {
      return NextResponse.json({ ok: false, error: stderr.trim() }, { status: 500 });
    }

    return NextResponse.json(JSON.parse(stdout.trim()));
  } catch (error) {
    const message = error instanceof Error ? error.message : "Failed to fetch trades";
    return NextResponse.json({ ok: false, error: message }, { status: 500 });
  }
}

export async function POST(req: NextRequest) {
  try {
    const body = await req.json();
    const action = body?.action;
    const ticket = String(body?.ticket ?? "");

    if (!["close", "cancel"].includes(action) || !ticket) {
      return NextResponse.json({ ok: false, error: "Invalid action or ticket" }, { status: 400 });
    }

    const { stdout, stderr } = await execFileAsync("python", [scriptPath, action, ticket], {
      cwd: process.cwd(),
      timeout: 20000,
    });

    if (stderr?.trim()) {
      return NextResponse.json({ ok: false, error: stderr.trim() }, { status: 500 });
    }

    return NextResponse.json(JSON.parse(stdout.trim()));
  } catch (error) {
    const message = error instanceof Error ? error.message : "Trade action failed";
    return NextResponse.json({ ok: false, error: message }, { status: 500 });
  }
}
