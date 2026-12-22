/* The local settings service is only reachable from this machine, never through an embed host. */
/* eslint-disable no-restricted-globals */
import type { SideChatModelSettings } from "./sideChat";

type ModeMap = Record<string, string>;
export const cap = (x: string) =>
  x === "xhigh" ? "xHigh" : x ? x[0].toUpperCase() + x.slice(1) : "未知";
/** Models billed per use by another vendor. DeepSeek runs through the Claude harness. */
export const routes: Record<string, { vendor: string; name: string; default?: string }> = {
  "deepseek-flash": { vendor: "DeepSeek", name: "DeepSeek V4.1 Flash", default: "high" },
};
/** Offered in every composer. Older and smaller models stay reachable for factory work. */
export const claudeModels = ["claude-opus-5-6", "claude-fable-5-2"];
/** What Claude uses until the user picks a level. GPT's default comes from its own config. */
export const claudeDefaultEffort = "high";
export const claudeEfforts = ["low", "medium", "high", "xhigh", "max"];
export const deepseekModels = ["deepseek-flash"];
export const deepseekEfforts = ["low", "high", "max"];
export const isDeepSeek = (model?: string | null) => !!model?.startsWith("deepseek-");
export const harnessOf = (model?: string | null) =>
  model?.startsWith("claude-") || isDeepSeek(model) ? "claude-sdk" : "codex";
/** Who receives the conversation. Crossing vendors always asks first. */
export const vendorOf = (model?: string | null) =>
  isDeepSeek(model) ? "DeepSeek" : harnessOf(model) === "claude-sdk" ? "Anthropic" : "OpenAI";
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
/** The Claude harness enforces the same choices with its own rules. */
export const claudeDesc: ModeMap = {
  manual: "读取文件无需批准，修改文件、运行命令或联网前询问",
  acceptEdits: "自动允许工作区内的文件修改，运行其他命令或联网前询问",
  plan: "只读文件并制定计划，禁止修改",
  auto: "自动执行，运行前先审查有风险的操作",
  dontAsk: "自动拒绝所有需要批准的操作",
  default: "跳过所有审批，可读写工作区外的文件、运行任何命令和访问网络",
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

interface SwitchTarget {
  model: string;
  effort?: string | null;
}
/** Moves an idle conversation to another model family in place, then reads it back. */
export async function switchModelFamily(id: string, { model, effort }: SwitchTarget) {
  const read = async () => {
    const res = await fetch(`/v1/sessions/${id}?include_items=false`, { cache: "no-store" });
    if (!res.ok) throw Error("读取会话失败");
    return res.json();
  };
  const before = await read();
  if (before.status !== "idle") throw Error("请等当前回合结束后再切换。");
  const res = await fetch("http://127.0.0.1:18769/switch", {
    method: "POST",
    headers: { "Content-Type": "text/plain" },
    body: JSON.stringify({
      sid: id,
      target: model,
      expected: [before.harness, before.model_override ?? null],
      ...(effort && harnessOf(model) === "claude-sdk" ? { effort } : {}),
    }),
    signal: AbortSignal.timeout(15000),
  });
  const result = await res.json();
  if (!res.ok) throw Error(result.error);
  const after = await read();
  if (after.harness !== result.harness || (after.model_override ?? null) !== result.model)
    throw Error("保存结果未确认，请刷新核对。");
}
