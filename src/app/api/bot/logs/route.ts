import fs from "node:fs/promises";
import path from "node:path";
import { NextResponse } from "next/server";

const logFile = path.join(process.cwd(), "data", "bot-log.json");

export async function GET() {
  try {
    const raw = await fs.readFile(logFile, "utf8");
    const logs = JSON.parse(raw);
    return NextResponse.json({ ok: true, logs: Array.isArray(logs) ? logs.slice(-40).reverse() : [] });
  } catch {
    return NextResponse.json({ ok: true, logs: [] });
  }
}
