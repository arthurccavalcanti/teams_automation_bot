// Ponte Python -> Cursor SDK
//
// Entrada (stdin, JSON): { prompt, model, runtime: "local" | "cloud", cwd, timeoutMs }
// Saída (stdout, uma linha JSON): { status, text, usage, model, runId, durationMs, error }
// A chave vem SOMENTE de process.env.CURSOR_API_KEY (nunca por argumento/stdin).
import { Agent } from "@cursor/sdk";

function emit(payload, code) {
  process.stdout.write(JSON.stringify(payload) + "\n");
  process.exitCode = code;
}

async function readStdin() {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  return JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}");
}

async function main() {
  const input = await readStdin();
  const apiKey = (process.env.CURSOR_API_KEY || "").trim();
  if (!apiKey) return emit({ status: "error", error: "CURSOR_API_KEY ausente" }, 2);
  if (!input.prompt) return emit({ status: "error", error: "prompt vazio" }, 2);

  const options = { apiKey, model: { id: input.model } };
  if (input.runtime === "cloud") options.cloud = { repos: [] };
  else options.local = { cwd: input.cwd || process.cwd() };

  const started = Date.now();
  const agent = await Agent.create(options);
  let timer;

  try {
    const run = await agent.send(input.prompt);
    const timeoutMs = Number(input.timeoutMs) > 0 ? Number(input.timeoutMs) : 180000;
    const timeout = new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error(`timeout após ${timeoutMs} ms`)), timeoutMs);
    });
    
    let result;
    try {
      result = await Promise.race([run.wait(), timeout]);
    } catch (error) {
      try { await run.cancel(); } catch { /* ignora */ }
      throw error;
    }

    const model = typeof result.model === "string" ? result.model : result.model?.id;
    emit({
      status: result.status,
      text: result.result ?? "",
      usage: result.usage ?? null,
      model: model ?? input.model,
      runId: result.id,
      durationMs: result.durationMs ?? Date.now() - started,
      error: result.error?.message ?? null,
    }, result.status === "finished" ? 0 : 1);
    
  } finally {
    clearTimeout(timer);
    try { await agent[Symbol.asyncDispose]?.(); } catch { /* ignora */ }
  }
}

main().catch((error) => emit({ status: "error", error: String(error?.message || error) }, 1));
