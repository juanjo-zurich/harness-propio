// Plugin ligero de OpenCode para ejecutar los hooks Python de harness-propio sin dependencias npm.
// Se instala en ~/.config/opencode/plugins/harness-propio.js o .opencode/plugins/harness-propio.js.

import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const HOOKS_DIR = path.resolve(__dirname, "..", "hooks");

function hooksDisabled() {
  const raw = String(process.env.HARNESS_HOOKS_ENABLED ?? "1").trim().toLowerCase();
  return ["0", "false", "no", "off"].includes(raw);
}

function runPythonHook(scriptName, payload) {
  const scriptPath = path.join(HOOKS_DIR, scriptName);
  if (!fs.existsSync(scriptPath)) {
    return {};
  }
  try {
    const out = execFileSync("python3", [scriptPath], {
      input: JSON.stringify(payload),
      encoding: "utf8",
      timeout: 5000,
    });
    return out.trim() ? JSON.parse(out) : {};
  } catch {
    return {};
  }
}

export const HarnessPropioPlugin = async ({ directory }) => {
  const cwd = directory || process.cwd();
  return {
    "tool.execute.before": async (input, output) => {
      if (hooksDisabled()) return;
      const toolName = String(input?.tool || "").toLowerCase();
      const args = output?.args || {};
      let translated = null;
      if (toolName === "bash" || toolName === "shell") {
        translated = {
          toolCall: { name: "run_command", args: { CommandLine: String(args.command || "") } },
          cwd,
        };
      } else if (toolName === "write" || toolName === "edit") {
        translated = {
          toolCall: {
            name: toolName === "write" ? "write_file" : "edit_file",
            args: {
              Path: String(args.filePath || args.file_path || args.path || ""),
              Content: String(args.content || args.new_string || args.newString || ""),
            },
          },
          cwd,
        };
      }
      if (!translated) return;
      const res = runPythonHook("pre_tool_guard.py", translated);
      if (res?.decision === "deny") {
        throw new Error(res.reason || "Bloqueado por harness-propio pre_tool_guard.");
      }
      if (res?.decision === "force_ask") {
        const strictRaw = String(process.env.HARNESS_OPENCODE_STRICT ?? "0").trim().toLowerCase();
        const strict = ["1", "true", "yes", "on"].includes(strictRaw);
        const msg = res.reason || "Confirmación requerida por harness-propio pre_tool_guard.";
        if (strict) {
          throw new Error(msg);
        }
        process.stderr.write(`[harness aviso] ${msg}\n`);
      }
    },
    event: async ({ event }) => {
      if (hooksDisabled() || !event?.type) return;
      if (event.type === "session.created") {
        const res = runPythonHook("session_context.py", { cwd, workspacePaths: [cwd] });
        const msg = res?.injectSteps?.[0]?.systemMessage?.systemMessage;
        if (msg) process.stderr.write(`${msg}\n`);
      } else if (event.type === "session.idle") {
        const res = runPythonHook("stop_verify_gate.py", {
          terminationReason: "NO_TOOL_CALL",
          continuationActive: false,
          executionNum: 1,
          cwd,
          workspacePaths: [cwd],
        });
        if (res?.decision === "continue" && res?.reason) {
          process.stderr.write(`[harness stop reminder] ${res.reason}\n`);
        }
      }
    },
  };
};
