/* The local settings service is only reachable from this machine, never through an embed host. */
/* eslint-disable no-restricted-globals */
import type { SideChatModelSettings } from "./sideChat";

type ModeMap = Record<string, string>;
export const cap = (x: string) =>
  x === "xhigh" ? "xHigh" : x ? x[0].toUpperCase() + x.slice(1) : "未知";
export const routes: Record<string, { vendor: string; name: string; default?: string }> = {
  "codex-deepseek-flash": { vendor: "DeepSeek", name: "DeepSeek V4.1 Flash", default: "high" },
  "codex-deepseek-v4-pro": { vendor: "DeepSeek", name: "DeepSeek V4 Pro", default: "high" },
  "codex-glm-5.3-flash": { vendor: "SiliconFlow", name: "GLM-5.3-Flash" },
};
/** Newest Claude of each family. All run in the current session with a 1M window. */
export const claudeModels = [
  "claude-opus-5-6",
  "claude-sonnet-5-6",
  "claude-fable-5-2",
  "claude-haiku-5-5",
];
export const claudeEfforts = ["low", "medium", "high", "xhigh", "max"];
export const harnessOf = (model?: string | null) =>
  model?.startsWith("claude-") ? "claude-sdk" : "codex";
export const modelName = (x: string) =>
  routes[x]?.name ||
  x
    ?.replace(/^claude-([a-z]+)-(\d+)-(\d+)$/, (_, f, a, b) => `Claude ${cap(f)} ${a}.${b}`)
    .match(/^Claude .*/)?.[0] ||
  x?.replace(/^gpt-([\d.]+)-(.*)$/, (_, v, n) => `GPT-${v} ${cap(n)}`) ||
  "模型待确认";
export const extra = ["max", "ultra", "persistent"];
export const modes: ModeMap = {
  manual: "只读 · 按请求审批",
  acceptEdits: "Accept Edits",
  plan: "Plan",
  auto: "Auto",
  dontAsk: "Don’t Ask",
  default: "Bypass Permissions",
};
export const desc: ModeMap = {
  manual: "读取文件无需批准，修改文件或联网前询问",
  acceptEdits: "自动允许工作区内的修改，写入其他位置或联网前询问",
  plan: "只读文件并制定计划，禁止修改和联网",
  auto: "允许修改工作区，由 Codex 自动审查其他权限请求",
  dontAsk: "允许修改工作区，自动拒绝需要额外批准的操作",
  default: "跳过命令审批，允许读写工作区外的文件和访问网络。仅建议在隔离环境中使用",
};
export interface Catalog {
  registered_role?: boolean;
  configured: string;
  models: Record<string, string[]>;
  prefs?: { mode?: string; extended?: Record<string, string> };
  defaults?: Record<string, string>;
}
function endpoint(id: string) {
  if (!/^[a-f0-9]{32}$/.test(id)) throw Error("侧聊编号无效");
  return `http://127.0.0.1:18765/${id}`;
}
export async function catalog(id: string): Promise<Catalog> {
  const r = await fetch(endpoint(id), { cache: "no-store", signal: AbortSignal.timeout(4500) });
  if (!r.ok) throw Error("无法读取本机设置");
  return r.json();
}
export async function applyLocalChoices(id: string, s: SideChatModelSettings) {
  const model = s.modelOverride;
  async function write(field: string, value: string) {
    const r = await fetch(endpoint(id), {
      method: "POST",
      headers: { "Content-Type": "text/plain" },
      body: JSON.stringify({ field, value, model }),
      signal: AbortSignal.timeout(4500),
    });
    if (!r.ok) throw Error("侧聊设置保存失败");
    const { prefs } = await catalog(id);
    if ((field === "mode" ? prefs?.mode : prefs?.extended?.[model!]) !== value)
      throw Error("侧聊设置读回不一致");
  }
  if (s.localMode) await write("mode", s.localMode);
  if (s.localEffort !== undefined) await write("extended", s.localEffort);
}
