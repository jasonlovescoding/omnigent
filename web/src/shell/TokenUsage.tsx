/* The local usage service is only reachable from this machine, never through an embed host. */
/* eslint-disable no-restricted-globals */
import type { ComponentType, ReactNode } from "react";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { GaugeIcon } from "lucide-react";
import { ClaudeBrandIcon, CodexBrandIcon, DeepSeekBrandIcon } from "@/components/icons/BrandIcons";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { modelName } from "@/lib/localChoices";
import { cn } from "@/lib/utils";

interface Window {
  used: number;
  /** Epoch seconds. */
  reset: number;
}
interface Account {
  windows?: Record<string, Window>;
  /** Epoch seconds of the last successful read. */
  at?: number;
  error?: string;
}
export interface UsageLimits {
  claude?: Account;
  codex?: Account;
  deepseek?: { funds?: Record<string, number> | null; at?: number | null };
}
interface ModelUse {
  input_tokens?: number;
  output_tokens?: number;
  cache_read_input_tokens?: number;
  cache_creation_input_tokens?: number;
}
type Icon = ComponentType<{ className?: string; size?: number | string }>;

const STALE_SECONDS = 900;

/** Percent left in a window, or null when it was never read or has since reset. */
export function remaining(window: Window | undefined, now: number): number | null {
  if (!window || window.reset <= now) return null;
  return Math.round(Math.min(100, Math.max(0, 100 - window.used)));
}

export function money(funds: Record<string, number> | null | undefined): string | null {
  if (!funds) return null;
  const [code, amount] =
    Object.entries(funds).find(([, value]) => value > 0) ?? Object.entries(funds)[0] ?? [];
  if (code === undefined || amount === undefined) return null;
  const sign = { CNY: "¥", USD: "$" }[code] ?? `${code} `;
  return `${sign}${amount.toFixed(2)}`;
}

const tone = (left: number) =>
  left >= 30 ? "text-emerald-500" : left >= 10 ? "text-amber-500" : "text-red-500";

/** A ring around the vendor's icon. The colored arc is what is left this week. */
function Gauge({ icon: Glyph, name, left }: { icon: Icon; name: string; left: number | null }) {
  const label = `${name} 本周额度${left === null ? "未知" : `剩 ${left}%`}`;
  return (
    <span
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={left ?? undefined}
      title={label}
      className="relative inline-flex size-6 shrink-0 items-center justify-center"
    >
      <svg viewBox="0 0 24 24" className="absolute inset-0 size-6! -rotate-90" aria-hidden>
        <circle
          cx="12"
          cy="12"
          r="10.5"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeDasharray={left === null ? "2 2.7" : undefined}
          className="opacity-20"
        />
        {left !== null && left > 0 && (
          <circle
            cx="12"
            cy="12"
            r="10.5"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            pathLength={100}
            strokeDasharray={`${left} 100`}
            className={tone(left)}
          />
        )}
      </svg>
      <Glyph className="size-3.5!" size={14} />
    </span>
  );
}

const day = (seconds: number) =>
  new Date(seconds * 1000).toLocaleString("zh-CN", {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
const count = (value: number) =>
  new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(value);

function Section({
  icon: Glyph,
  title,
  children,
}: {
  icon?: Icon;
  title: string;
  children: ReactNode;
}) {
  return (
    <section className="space-y-1.5 border-t border-border pt-3 first:border-0 first:pt-0">
      <h4 className="flex items-center gap-2 font-medium">
        {Glyph && <Glyph className="size-4" size={16} />}
        {title}
      </h4>
      {children}
    </section>
  );
}

const windowName = (key: string) =>
  key === "week" ? "本周" : key === "session" ? "5 小时" : /^\d/.test(key) ? key : `${key} 本周`;

function Limits({ account, now }: { account?: Account; now: number }) {
  const windows = Object.entries(account?.windows ?? {}).sort(
    ([a], [b]) => Number(b === "week") - Number(a === "week"),
  );
  if (windows.length === 0)
    return <p className="text-muted-foreground">{account?.error ? "读取失败" : "正在读取…"}</p>;
  return (
    <>
      {windows.map(([key, window]) => {
        const left = remaining(window, now);
        return (
          <div key={key} className="space-y-1">
            <div className="flex justify-between gap-3 tabular-nums">
              <span>{windowName(key)}</span>
              <span>
                {left === null ? "等待更新" : `剩 ${left}%`}
                <span className="ml-2 text-muted-foreground">{day(window.reset)} 重置</span>
              </span>
            </div>
            <div className="h-1 overflow-hidden rounded-full bg-muted">
              <div
                className={cn("h-full rounded-full bg-current", tone(left ?? 100))}
                style={{ width: `${left ?? 0}%` }}
              />
            </div>
          </div>
        );
      })}
      {account?.at !== undefined && now - account.at > STALE_SECONDS && (
        <p className="text-muted-foreground">上次读取 {day(account.at)}，之后未能更新</p>
      )}
    </>
  );
}

/** Tokens the open conversation has used, whichever models answered. */
function SessionUse({ id }: { id: string }) {
  const { data } = useQuery({
    queryKey: ["token-usage", id],
    queryFn: async (): Promise<Record<string, ModelUse>> => {
      const res = await fetch(`/v1/sessions/${id}?include_items=false`, { cache: "no-store" });
      if (!res.ok) throw new Error("session");
      return (await res.json()).usage_by_model ?? {};
    },
    staleTime: 0,
  });
  const rows = Object.entries(data ?? {});
  if (rows.length === 0) return <p className="text-muted-foreground">还没有记录</p>;
  return (
    <table className="w-full tabular-nums">
      <thead className="text-left text-muted-foreground">
        <tr>
          <th className="font-normal">模型</th>
          <th className="text-right font-normal">输入</th>
          <th className="text-right font-normal">其中缓存</th>
          <th className="text-right font-normal">输出</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(([model, use]) => {
          const cached = use.cache_read_input_tokens ?? 0;
          const input = (use.input_tokens ?? 0) + cached + (use.cache_creation_input_tokens ?? 0);
          return (
            <tr key={model}>
              <td>{modelName(model)}</td>
              <td className="text-right">{count(input)}</td>
              <td className="text-right">{count(cached)}</td>
              <td className="text-right">{count(use.output_tokens ?? 0)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/** Sidebar row: weekly quota left on Claude and Codex, and the DeepSeek balance. */
export function TokenUsage({ className }: { className?: string }) {
  const local = location.origin === "http://127.0.0.1:6767";
  const [open, setOpen] = useState(false);
  const { data, isError, dataUpdatedAt } = useQuery({
    queryKey: ["token-usage-limits"],
    queryFn: async (): Promise<UsageLimits> => {
      const res = await fetch("http://127.0.0.1:18765/usage", {
        cache: "no-store",
        signal: AbortSignal.timeout(5000),
      });
      if (!res.ok) throw new Error("usage");
      return res.json();
    },
    enabled: local,
    refetchInterval: 60_000,
    retry: 1,
  });
  if (!local) return null;
  const now = Math.max(dataUpdatedAt, Date.now()) / 1000;
  const claude = remaining(data?.claude?.windows?.week, now);
  const codex = remaining(data?.codex?.windows?.week, now);
  const balance = money(data?.deepseek?.funds);
  const session = /^\/c\/([0-9a-f]{32})(?:\/|$)/.exec(location.pathname)?.[1];
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button variant="ghost" className={className} data-testid="token-usage">
          <GaugeIcon className="ui-icon text-muted-foreground" />
          <span className="truncate">Token usage</span>
          <span className="ml-auto flex shrink-0 items-center gap-1.5 text-foreground">
            <Gauge icon={ClaudeBrandIcon} name="Claude" left={claude} />
            <Gauge icon={CodexBrandIcon} name="Codex" left={codex} />
            <span
              className="ml-0.5 flex items-center gap-1 text-xs tabular-nums"
              title={`DeepSeek 余额 ${balance ?? "未知"}`}
            >
              <DeepSeekBrandIcon className="size-4!" size={16} />
              {balance ?? "—"}
            </span>
          </span>
        </Button>
      </PopoverTrigger>
      <PopoverContent side="right" align="start" className="w-84 space-y-3 text-xs">
        {isError && !data && (
          <p className="text-muted-foreground">本机用量服务没有响应，正在重试。</p>
        )}
        <Section icon={ClaudeBrandIcon} title="Claude Max">
          <Limits account={data?.claude} now={now} />
        </Section>
        <Section icon={CodexBrandIcon} title="Codex">
          <Limits account={data?.codex} now={now} />
        </Section>
        <Section icon={DeepSeekBrandIcon} title="DeepSeek">
          <div className="flex justify-between tabular-nums">
            <span>余额</span>
            <span>{balance ?? "读取失败"}</span>
          </div>
        </Section>
        {session && open && (
          <Section title="本会话">
            <SessionUse id={session} />
          </Section>
        )}
      </PopoverContent>
    </Popover>
  );
}
