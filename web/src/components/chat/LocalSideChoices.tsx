import { useQuery } from "@tanstack/react-query";
import { catalog } from "@/lib/localChoices";
import type { SideChatModelSettings as Settings } from "@/lib/sideChat";

/** Slot that sessionControls.js fills with the same controls as the main composer. */
export function LocalSideChoices({
  id,
  harness,
  draft,
  pending,
  disabled,
  model,
  effort,
  save,
  refresh,
}: {
  id: string;
  harness?: string;
  draft?: Settings;
  pending: boolean;
  disabled: boolean;
  model?: string;
  effort?: string | null;
  save: (settings: Settings) => void;
  /** Re-read the side chat after its model family changed outside React. */
  refresh: () => void;
}) {
  const { data, isError, refetch } = useQuery({
    queryKey: ["side-local", id],
    queryFn: () => catalog(id),
    retry: 1,
    staleTime: 0,
    refetchInterval: 15000,
  });
  if (!data)
    return (
      <button type="button" onClick={() => void refetch()}>
        {isError ? "设置读取失败 · 重试" : "读取设置…"}
      </button>
    );
  const controls = { id, harness, draft, pending, disabled, model, effort, save, refresh, d: data };
  return (
    <div
      className="flex min-w-0 items-center gap-1"
      data-testid="local-side-settings"
      ref={(node) => {
        if (node) Object.assign(node, { sa192: controls });
      }}
    />
  );
}
