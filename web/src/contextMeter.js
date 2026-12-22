// The session's one context meter: percent used, detail and compaction.
/* Local-only: this file never runs in an embed, so it calls fetch directly. */
/* eslint-disable no-restricted-globals */
(() => {
  if (window.__compactMeter || window.top !== window) return;
  if (location.origin !== "http://127.0.0.1:6767") return;
  window.__compactMeter = true;
  const style = document.createElement("style");
  // The built-in ring shows the same number without the percent or compaction.
  style.textContent =
    'body:has(#session-context-wheel) [data-testid="composer-context-ring"]:not([data-side-chat-pane] *){display:none}';
  document.head.append(style);

  const session = () => location.pathname.match(/^\/c\/([a-f0-9]{32})(?:\/|$)/)?.[1];
  const format = (n) => n.toLocaleString("en-US");
  const KINDS = {
    system_prompt: "系统提示",
    tools: "工具",
    attachments: "附件",
    history: "对话与工具记录",
    other: "工具定义及其他",
  };
  let id,
    label,
    hint,
    timer,
    breakdownKey,
    generation = 0;

  function display({ used, window: cap, model, compacted }) {
    const known = Number.isSafeInteger(used) && used >= 0;
    const bounded = Number.isSafeInteger(cap) && cap > 0;
    const percent = known && bounded ? Math.min(100, Math.round((100 * used) / cap)) : null;
    if (compacted) {
      label = "已压缩";
      hint = "上下文已压缩，准确用量会在下一条回复后更新。";
      return;
    }
    label = percent !== null ? `${percent}%` : known ? format(used) : "—";
    hint = !known
      ? "还没有用量记录，发送一条消息后显示。"
      : bounded
        ? `已用 ${format(used)} / ${format(cap)} tokens（${percent}%）`
        : `已用 ${format(used)} tokens，窗口大小未知`;
    if (model) hint += ` · ${model}`;
    if (percent >= 85) hint += "。建议压缩。";
  }

  const json = async (url) => {
    const response = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(6000) });
    if (!response.ok) throw Error(`HTTP ${response.status}`);
    return response.json();
  };

  async function refresh(key, seq) {
    const current = () => key === session() && seq === generation;
    if (!current()) return;
    try {
      const data = await json(`/v1/sessions/${key}?include_items=false`);
      let reading = { used: data.last_total_tokens, window: data.context_window };
      if (data.harness === "codex") {
        // Codex reports its real window and post-compaction usage in its own thread.
        const { context_snapshot: snapshot } = await json(`http://127.0.0.1:18765/${key}`).catch(
          () => ({}),
        );
        // Without it the stored window may still be the previous model's.
        reading = snapshot
          ? { used: snapshot.used, window: snapshot.window, model: snapshot.model }
          : { used: data.last_total_tokens };
      } else if (data.status === "idle") {
        const newest = (await json(`/v1/sessions/${key}/items?limit=1&order=desc`)).data?.[0];
        reading.compacted = newest?.type === "compaction";
      }
      if (!current()) return;
      display(reading);
    } catch {
      if (!current()) return;
      label = "—";
      hint = "暂时读不到用量。";
    }
    timer = setTimeout(() => refresh(key, seq), document.hidden ? 60000 : 5000);
  }

  // Where the window went, from the server's own estimate.
  async function showBreakdown(panel, key) {
    const list = document.createElement("div");
    list.dataset.contextBreakdown = "";
    list.style.cssText =
      "font-size:12px;opacity:.75;margin-top:4px;font-variant-numeric:tabular-nums";
    panel.append(list);
    try {
      const { categories = [], estimates_exceed_measured: inconsistent } = await json(
        `/v1/sessions/${key}/context-breakdown`,
      );
      // Mid-turn the estimate already counts items the last measurement predates.
      if (inconsistent) return list.remove();
      list.textContent = categories
        .filter((c) => c.tokens > 0 && KINDS[c.kind])
        .sort((a, b) => b.tokens - a.tokens)
        .map((c) => `${KINDS[c.kind]} ${format(c.tokens)}`)
        .join(" · ");
      if (list.textContent) list.textContent = `估算构成：${list.textContent}`;
    } catch {
      list.remove();
    }
  }

  function update() {
    const key = session();
    if (key !== id) {
      id = key;
      generation++;
      clearTimeout(timer);
      label = "…";
      hint = "正在读取用量";
      if (key) refresh(key, generation);
    }
    const button = document.getElementById("compact192");
    let ring = document.getElementById("session-context-wheel");
    const links = document.querySelector(
      '[data-testid="composer-session-links"]:not([data-side-chat-pane] *)',
    );
    if (!key || !button || !links) {
      ring?.remove();
      if (button) button.hidden = false;
      return;
    }
    if (!ring) {
      ring = document.createElement("button");
      ring.type = "button";
      ring.id = "session-context-wheel";
      ring.style.cssText =
        "display:inline-flex;align-items:center;gap:5px;padding:0 4px;height:26px;cursor:pointer;flex:none;white-space:nowrap;font-size:12px;font-variant-numeric:tabular-nums";
      ring.onclick = () => document.getElementById("compact192")?.click();
    }
    if (links.nextElementSibling !== ring) links.after(ring);
    button.hidden = true;
    const percent = label.endsWith("%") ? parseInt(label) : null;
    const title = `上下文 ${hint} 点击查看或压缩`;
    if (ring.title !== title) {
      ring.title = title;
      ring.setAttribute("aria-label", title);
      ring.style.color = percent >= 85 ? "#e99c42" : "inherit";
      const arc = percent
        ? `<circle cx="12" cy="12" r="9" transform="rotate(-90 12 12)" pathLength="100" stroke-dasharray="${percent} 100"/>`
        : "";
      ring.innerHTML = `<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="3"><circle cx="12" cy="12" r="9" opacity=".22"/>${arc}</svg>`;
      const value = document.createElement("span");
      value.textContent = label;
      ring.append(value);
    }
    const panel = document.querySelector("#compact192-dialog form");
    if (panel) {
      let row = panel.querySelector("[data-context-info]");
      if (!row) {
        row = document.createElement("div");
        row.dataset.contextInfo = "";
        row.style.cssText = "font-size:13px;opacity:.85;margin-top:8px";
        panel.append(row);
        breakdownKey = null;
      }
      if (row.textContent !== hint) row.textContent = hint;
      if (breakdownKey !== key) {
        breakdownKey = key;
        void showBreakdown(panel, key);
      }
    }
  }
  setInterval(update, 650);
  update();
})();
