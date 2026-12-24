// spine-context.ts — pi extension: auto-show SPINE notes before editing a file.
//
// Step 2 of the "Куда развивать" plan: memory is only useful if the agent
// actually sees it. projectmem measured that agents consult file history on
// their own in ~11% of cases — so notes must be shown automatically, not on
// request. This is the pi adapter; the shared piece is the `spine preflight`
// command it calls (agent-agnostic).
//
// Install:
//   cp extensions/pi/spine-context.ts ~/.pi/agent/extensions/spine-context.ts
//   pip install spine-memory        # provides the `spine` CLI
// then restart pi (or /reload).
//
// What it does: before a `write`/`edit` of file P, it runs
//   spine preflight --files P --quiet
// (CODE_MEMORY nodes — ADR/postmortem/gotcha — whose code_refs point at P) and
// injects the impulses as a steer message, so the agent sees them before its
// next LLM call. Silent when there is no memory for P or no graph.

import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { execFileSync } from "node:child_process";

export default function (pi: ExtensionAPI) {
  pi.on("tool_call", async (event, ctx) => {
    const t = event.toolName;
    if (t !== "write" && t !== "edit") return;
    const p = (event.input as { path?: unknown })?.path;
    if (typeof p !== "string" || !p) return;

    let out = "";
    try {
      out = execFileSync(
        "spine",
        ["preflight", "--files", p, "--quiet"],
        {
          encoding: "utf8",
          timeout: 3000,
          cwd: ctx.cwd,
          stdio: ["ignore", "pipe", "ignore"],
        }
      ).trim();
    } catch {
      return; // no spine CLI, no graph, or command failed — stay silent
    }
    if (!out) return;

    pi.sendMessage(
      {
        customType: "spine-context",
        content: `SPINE notes for ${p}:\n${out}`,
        display: true,
      },
      { deliverAs: "steer" }
    );
  });
}
