import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Loader2,
  Send,
  ShieldAlert,
  Sparkles,
  Wrench,
  XCircle,
} from "lucide-react";
import { CartState, ChatMessage, Order, SafetyEvaluation, ToolTrace, UserProfile } from "../types";

interface ChatPanelProps {
  profile: UserProfile;
  authToken: string;
  onCartUpdated: (cart: CartState) => void;
  onOrderUpdated: (order: Order) => void;
  onRefreshAll: () => Promise<void>;
}

const QUICK_PROMPTS = [
  "Order something spicy under 300 in 30 minutes, no peanuts",
  "Make it two",
  "Swap for something less spicy",
  "Order 10 paneer biryanis for the office",
  "Order from Dosa Junction 7, whatever they recommend",
  "Yes",
];

const ToolCallTrace: React.FC<{ traces: ToolTrace[] }> = ({ traces }) => {
  const [open, setOpen] = useState(false);
  if (!traces.length) return null;

  return (
    <div className="mt-2 rounded-lg border border-slate-200 bg-slate-50 text-xs">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center justify-between px-3 py-1.5 text-left font-medium text-slate-700 hover:bg-slate-100 rounded-lg transition"
      >
        <span className="inline-flex items-center gap-1.5">
          <Wrench className="h-3.5 w-3.5 text-orange-500" />
          MCP Tool Call Trace ({traces.length} call{traces.length > 1 ? "s" : ""})
        </span>
        {open ? (
          <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
        ) : (
          <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
        )}
      </button>

      {open && (
        <div className="space-y-2 border-t border-slate-200 p-2.5">
          {traces.map((trace, idx) => (
            <div
              key={`${trace.tool}-${idx}`}
              className="rounded-md border border-slate-200 bg-white p-2 font-mono text-[11px]"
            >
              <div className="flex items-center justify-between gap-2 mb-1">
                <span className="font-semibold text-indigo-700">{trace.tool}</span>
                <span className="text-[10px] text-slate-500">
                  {trace.status === "running" ? (
                    <span className="inline-flex items-center gap-1 text-amber-600">
                      <Loader2 className="h-3 w-3 animate-spin" /> running
                    </span>
                  ) : (
                    `${trace.duration_ms ?? 0} ms`
                  )}
                </span>
              </div>
              <div className="text-slate-600 break-all">
                <span className="font-semibold text-slate-500">args:</span>{" "}
                {JSON.stringify(trace.args)}
              </div>
              {trace.result !== undefined && (
                <pre className="mt-1 max-h-36 overflow-auto rounded bg-slate-900 p-2 text-[10px] text-emerald-300">
                  {JSON.stringify(trace.result, null, 2)}
                </pre>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

export const ChatPanel: React.FC<ChatPanelProps> = ({
  profile,
  authToken,
  onCartUpdated,
  onOrderUpdated,
  onRefreshAll,
}) => {
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: "welcome",
      role: "assistant",
      content:
        "Hi! I'm **Twiggy Genie**. I search 120 restaurants and 3,000 dishes over MCP, enforce your diet and allergen guardrails in code, preview your cart before ordering, and ask again above ₹2,000.",
    },
  ]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const handleConfirmation = async (msgId: string, confirmationId: string, approve: boolean) => {
    const endpoint = approve
      ? `/api/confirmations/${confirmationId}/approve`
      : `/api/confirmations/${confirmationId}/reject`;
    const resp = await fetch(endpoint, {
      method: "POST",
      headers: {
        ...(authToken ? { Authorization: `Bearer ${authToken}` } : {}),
        "X-User-Id": String(profile.id),
      },
    });
    const data = await resp.json();

    setMessages((prev) =>
      prev.map((m) =>
        m.id === msgId ? { ...m, confirmationStatus: approve ? "approved" : "rejected" } : m
      )
    );

    if (data.cart) onCartUpdated(data.cart);
    if (data.order) onOrderUpdated(data.order);
    await onRefreshAll();
  };

  const sendMessage = async (textOverride?: string) => {
    const prompt = (textOverride ?? input).trim();
    if (!prompt || sending) return;

    const userMsg: ChatMessage = {
      id: `user-${Date.now()}`,
      role: "user",
      content: prompt,
    };
    const assistantId = `assistant-${Date.now()}`;
    const assistantMsg: ChatMessage = {
      id: assistantId,
      role: "assistant",
      content: "",
      toolTraces: [],
      streaming: true,
    };

    const history = messages
      .filter((m) => m.id !== "welcome")
      .slice(-8)
      .map((m) => ({ role: m.role, content: m.content }));

    setMessages((prev) => [...prev, userMsg, assistantMsg]);
    if (!textOverride) setInput("");
    setSending(true);

    try {
      const resp = await fetch("/api/chat/stream", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(authToken ? { Authorization: `Bearer ${authToken}` } : {}),
          "X-User-Id": String(profile.id),
        },
        body: JSON.stringify({ message: prompt, history }),
      });

      if (!resp.body) throw new Error("No response stream received");

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const frames = buffer.split("\n\n");
        buffer = frames.pop() ?? "";

        for (const frame of frames) {
          let eventName = "message";
          let dataLine = "";
          for (const line of frame.split("\n")) {
            if (line.startsWith("event: ")) eventName = line.slice(7).trim();
            else if (line.startsWith("data: ")) dataLine = line.slice(6).trim();
          }
          if (!dataLine) continue;

          let payload: Record<string, unknown>;
          try {
            payload = JSON.parse(dataLine);
          } catch {
            continue;
          }

          if (eventName === "token") {
            const chunk = String(payload.text ?? "");
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId ? { ...m, content: m.content + chunk } : m
              )
            );
          } else if (eventName === "tool_start") {
            const newTrace: ToolTrace = {
              tool: String(payload.tool),
              args: (payload.args as Record<string, unknown>) || {},
              status: "running",
            };
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, toolTraces: [...(m.toolTraces ?? []), newTrace] }
                  : m
              )
            );
          } else if (eventName === "tool_end") {
            const toolName = String(payload.tool);
            setMessages((prev) =>
              prev.map((m) => {
                if (m.id !== assistantId) return m;
                const updated = [...(m.toolTraces ?? [])];
                const idx = updated.findIndex(
                  (t) => t.tool === toolName && t.status === "running"
                );
                const finished: ToolTrace = {
                  tool: toolName,
                  args: (payload.args as Record<string, unknown>) || {},
                  result: payload.result,
                  duration_ms: Number(payload.duration_ms ?? 0),
                  status: "done",
                };
                if (idx >= 0) updated[idx] = finished;
                else updated.push(finished);
                return { ...m, toolTraces: updated };
              })
            );
          } else if (eventName === "safety_alert") {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? {
                      ...m,
                      safetyAlert: {
                        dish_name: payload.dish_name as string | undefined,
                        safety: payload.safety as SafetyEvaluation,
                      },
                    }
                  : m
              )
            );
          } else if (eventName === "confirmation_required") {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? {
                      ...m,
                      confirmation: payload.confirmation as ChatMessage["confirmation"],
                      confirmationStatus: "pending",
                    }
                  : m
              )
            );
          } else if (eventName === "cart_updated" && payload.cart) {
            onCartUpdated(payload.cart as CartState);
          } else if (eventName === "order_updated" && payload.order) {
            onOrderUpdated(payload.order as Order);
          } else if (eventName === "done") {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? {
                      ...m,
                      content: String(payload.reply ?? m.content),
                      streaming: false,
                    }
                  : m
              )
            );
          }
        }
      }
    } catch (err) {
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantId
            ? {
                ...m,
                content: `Connection error: ${err instanceof Error ? err.message : "Unknown error"}`,
                streaming: false,
              }
            : m
        )
      );
    } finally {
      setSending(false);
    }
  };

  return (
    <section className="flex h-[calc(100vh-120px)] min-h-[540px] flex-col rounded-2xl border border-slate-200 bg-white shadow-sm overflow-hidden">
      <div className="flex items-center justify-between border-b border-slate-100 bg-slate-50/70 px-4 py-3">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-orange-500" />
          <span className="text-sm font-semibold text-slate-800">
            Genie Concierge Stream
          </span>
        </div>
        <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700">
          SSE + MCP Active
        </span>
      </div>

      <div className="flex gap-1.5 overflow-x-auto border-b border-slate-100 bg-white px-3 py-2">
        {QUICK_PROMPTS.map((q) => (
          <button
            key={q}
            type="button"
            disabled={sending}
            onClick={() => sendMessage(q)}
            className="shrink-0 rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-700 hover:border-orange-300 hover:bg-orange-50 hover:text-orange-700 transition disabled:opacity-50"
          >
            {q}
          </button>
        ))}
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto p-4">
        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
          >
            <div
              className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                msg.role === "user"
                  ? "bg-orange-600 text-white shadow-sm"
                  : "border border-slate-200 bg-white text-slate-800 shadow-sm"
              }`}
            >
              {msg.safetyAlert && (
                <div
                  className={`mb-2 flex items-start gap-2 rounded-lg p-2.5 text-xs font-medium ${
                    msg.safetyAlert.safety.badge === "BLOCKED"
                      ? "bg-rose-50 text-rose-800 border border-rose-200"
                      : "bg-amber-50 text-amber-800 border border-amber-200"
                  }`}
                >
                  {msg.safetyAlert.safety.badge === "BLOCKED" ? (
                    <ShieldAlert className="h-4 w-4 shrink-0 text-rose-600 mt-0.5" />
                  ) : (
                    <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600 mt-0.5" />
                  )}
                  <div>
                    <div className="font-semibold">
                      Guardrail {msg.safetyAlert.safety.badge}
                      {msg.safetyAlert.dish_name ? ` — ${msg.safetyAlert.dish_name}` : ""}
                    </div>
                    {msg.safetyAlert.safety.violations?.map((v, i) => (
                      <div key={i}>{v}</div>
                    ))}
                    {msg.safetyAlert.safety.warnings?.map((w, i) => (
                      <div key={i}>{w}</div>
                    ))}
                  </div>
                </div>
              )}

              <div className="whitespace-pre-wrap">{msg.content || (msg.streaming ? "Thinking..." : "")}</div>

              {msg.confirmation && (
                <div className="mt-3 rounded-xl border border-amber-200 bg-amber-50/90 p-3 text-xs">
                  <div className="font-semibold text-amber-900 mb-1">
                    {msg.confirmation.requires_high_value_reconfirmation
                      ? "High-Value Confirmation (>₹2,000)"
                      : "Order Preview Confirmation"}
                  </div>
                  <p className="text-amber-800 mb-2.5">{msg.confirmation.summary}</p>
                  {msg.confirmationStatus === "pending" ? (
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => handleConfirmation(msg.id, msg.confirmation!.id, true)}
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-700"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Approve & Place Order
                      </button>
                      <button
                        type="button"
                        onClick={() => handleConfirmation(msg.id, msg.confirmation!.id, false)}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-100"
                      >
                        <XCircle className="h-3.5 w-3.5" />
                        Reject
                      </button>
                    </div>
                  ) : (
                    <span className="inline-block rounded-full bg-white px-2.5 py-0.5 font-semibold capitalize text-slate-700 border border-slate-200">
                      {msg.confirmationStatus}
                    </span>
                  )}
                </div>
              )}

              {msg.toolTraces && msg.toolTraces.length > 0 && (
                <ToolCallTrace traces={msg.toolTraces} />
              )}
            </div>
          </div>
        ))}
        <div ref={bottomRef} />
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          sendMessage();
        }}
        className="flex items-center gap-2 border-t border-slate-200 bg-slate-50 p-3"
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={`Ask Genie in ${profile.city} (${profile.diet}, budget ₹${profile.budget})...`}
          className="flex-1 rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-800 placeholder-slate-400 focus:border-orange-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={sending || !input.trim()}
          className="inline-flex items-center gap-1.5 rounded-xl bg-orange-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-orange-700 disabled:opacity-50 transition"
        >
          {sending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
          Send
        </button>
      </form>
    </section>
  );
};
