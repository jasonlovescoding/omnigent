import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TokenUsage, money, remaining, type UsageLimits } from "./TokenUsage";

const later = Date.now() / 1000 + 86_400;
const now = Date.now() / 1000;
let answer: UsageLimits | null;

beforeEach(() => {
  vi.stubGlobal("location", { origin: "http://127.0.0.1:6767", pathname: "/inbox" });
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => {
      if (!answer) throw new Error("down");
      return { ok: true, json: async () => answer };
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retryDelay: 0 } } });
  render(
    <QueryClientProvider client={client}>
      <TokenUsage />
    </QueryClientProvider>,
  );
}

describe("TokenUsage", () => {
  it("shows what is left for each vendor", async () => {
    answer = {
      claude: { windows: { week: { used: 4, reset: later } }, at: now },
      codex: { windows: { week: { used: 86, reset: later } }, at: now },
      deepseek: { funds: { USD: 0, CNY: 140.59 }, at: now },
    };
    show();
    expect(await screen.findByRole("meter", { name: "Claude 本周额度剩 96%" })).toBeTruthy();
    expect(screen.getByRole("meter", { name: "Codex 本周额度剩 14%" })).toBeTruthy();
    expect(screen.getByText("¥140.59")).toBeTruthy();
    fireEvent.click(screen.getByTestId("token-usage"));
    expect(await screen.findByText("Claude Max")).toBeTruthy();
    expect(screen.queryByText("本会话")).toBeNull();
  });

  it("never invents a number when a reading is missing", async () => {
    answer = { claude: { error: "TimeoutExpired" } };
    show();
    expect(await screen.findByRole("meter", { name: "Claude 本周额度未知" })).toBeTruthy();
    expect(screen.getByText("—")).toBeTruthy();
  });

  it("treats a window past its reset as unknown", () => {
    expect(remaining({ used: 90, reset: 100 }, 101)).toBeNull();
    expect(remaining({ used: 37.6, reset: 100 }, 99)).toBe(62);
    expect(money({ USD: 0, CNY: 0 })).toBe("$0.00");
    expect(money(null)).toBeNull();
  });
});
