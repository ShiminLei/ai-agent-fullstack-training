import type { ExtensionAPI, ToolDefinition } from "@earendil-works/pi-coding-agent";
import memoryExtension from "../node_modules/pi-okf-memory/src/pi/index.ts";

// This adapter keeps the plugin's actual handlers and exposes them to the offline RPC check.
export default function verifyExtension(pi: ExtensionAPI) {
  const tools = new Map<string, ToolDefinition>();
  memoryExtension(new Proxy(pi, {
    get(target, property, receiver) {
      if (property === "registerTool") {
        return (tool: ToolDefinition) => {
          tools.set(tool.name, tool);
          target.registerTool(tool);
        };
      }
      return Reflect.get(target, property, receiver);
    },
  }));

  pi.registerCommand("memory-check", {
    description: "Run an actual memory handler for the offline assignment check",
    async handler(input, ctx) {
      const { name, params } = JSON.parse(input);
      const tool = tools.get(name);
      if (!tool) throw new Error(`Unknown memory tool: ${name}`);
      const result = await tool.execute("memory-check", params, undefined, undefined, ctx as Parameters<ToolDefinition["execute"]>[4]);
      ctx.ui.notify(JSON.stringify(result));
    },
  });
}
