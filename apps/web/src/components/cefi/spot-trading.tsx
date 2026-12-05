"use client";

import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { createChart, ColorType, IChartApi, CandlestickSeries } from "lightweight-charts";
import { GlassPanel } from "@/components/ui/glass-panel";
import { api, queryKeys } from "@/lib/api";
import { cn } from "@/lib/utils";
import { toastAction } from "@/hooks/use-toast-action";

function chartLocale(): string {
  try {
    // Some host environments expose POSIX tags such as en-US@posix. The
    // chart forwards its locale to Intl, which accepts canonical BCP 47 tags.
    const language = typeof navigator === "undefined" ? "en-US" : navigator.language;
    return Intl.getCanonicalLocales(language)[0] || "en-US";
  } catch {
    return "en-US";
  }
}

export function SpotTrading() {
  const chartRef = useRef<HTMLDivElement>(null);
  const qc = useQueryClient();
  const [price, setPrice] = useState(68432.18);
  const [change, setChange] = useState(1.92);
  const [side, setSide] = useState<"buy" | "sell">("buy");
  const [amount, setAmount] = useState("0.01");
  const [orderType, setOrderType] = useState("limit");
  const [submitting, setSubmitting] = useState(false);
  const [chartError, setChartError] = useState(false);

  useEffect(() => {
    if (!chartRef.current) return;
    let disposed = false;
    const chart = createChart(chartRef.current, {
      localization: { locale: chartLocale() },
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: "#7a8ba3" },
      grid: { vertLines: { color: "rgba(0,242,255,0.05)" }, horzLines: { color: "rgba(0,242,255,0.05)" } },
      width: chartRef.current.clientWidth,
      height: 220,
    });
    const series = chart.addSeries(CandlestickSeries, {
      upColor: "#00ff88", downColor: "#ff4466", borderVisible: false,
      wickUpColor: "#00ff88", wickDownColor: "#ff4466",
    });

    api.cefi.chart("BTC/USDT").then((data) => {
      if (disposed) return;
      series.setData(data.candles.map((c, i) => ({ ...c, time: i as never })));
      if (data.candles.length) setPrice(data.candles[data.candles.length - 1].close);
    }).catch(() => { if (!disposed) setChartError(true); });
    api.cefi.ticker().then((d) => {
      if (disposed) return;
      const btc = d.pairs.find((p) => p.symbol === "BTC/USDT");
      if (btc) { setPrice(btc.price); setChange(btc.change); }
    }).catch(() => { /* The visible simulation chart can still load independently. */ });

    const wsUrl = process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000";
    let ws: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout>;
    const connectWs = () => {
      if (disposed) return;
      try {
        ws = new WebSocket(`${wsUrl}/ws/ticker`);
        ws.onmessage = (e) => {
          const data = JSON.parse(e.data);
          const btc = data.pairs?.find((p: { symbol: string }) => p.symbol === "BTC/USDT");
          if (btc) { setPrice(btc.price); setChange(btc.change); }
        };
        ws.onclose = () => { if (!disposed) reconnectTimer = setTimeout(connectWs, 5000); };
        ws.onerror = () => ws?.close();
      } catch { /* REST fallback above */ }
    };
    connectWs();

    const ro = new ResizeObserver(() => {
      if (chartRef.current) chart.applyOptions({ width: chartRef.current.clientWidth });
    });
    ro.observe(chartRef.current);
    return () => {
      disposed = true;
      chart.remove();
      ro.disconnect();
      clearTimeout(reconnectTimer);
      if (ws) { ws.onclose = ws.onerror = ws.onmessage = null; ws.close(); }
    };
  }, []);

  const placeOrder = async () => {
    setSubmitting(true);
    await toastAction(
      () => api.cefi.placeOrder({ pair: "BTC/USDT", side, order_type: orderType, price, amount: parseFloat(amount) }),
      {
        loading: "Placing order...",
        success: (r) => `${side.toUpperCase()} order ${(r as { status: string }).status}`,
        error: "Order failed",
      }
    );
    qc.invalidateQueries({ queryKey: queryKeys.cefiOrders });
    qc.invalidateQueries({ queryKey: queryKeys.cefiAccount });
    setSubmitting(false);
  };

  return (
    <GlassPanel title="Spot Trading" className="col-span-2 animate-fade-in">
      <div className="mb-2 flex flex-wrap items-baseline gap-3">
        <span className="text-lg font-bold">BTC/USDT</span>
        <span className="font-mono text-xl font-bold text-[var(--accent-cyan)]">${price.toLocaleString(undefined, { minimumFractionDigits: 2 })}</span>
        <span className={cn("text-sm font-mono", change >= 0 ? "text-[var(--accent-green)]" : "text-[var(--accent-red)]")}>
          {change >= 0 ? "+" : ""}{change.toFixed(2)}%
        </span>
      </div>
      <div ref={chartRef} className="mb-3 w-full" />
      {chartError && <p role="status" className="mb-2 text-xs text-[var(--accent-red)]">Simulation chart unavailable; try reloading this page.</p>}
      <div className="flex gap-2">
        <button onClick={() => setSide("buy")} className={cn("flex-1 rounded-lg py-2 text-sm font-bold transition-all", side === "buy" ? "bg-[var(--accent-green)] text-black" : "bg-[rgba(0,255,136,0.1)] text-[var(--accent-green)]")}>Buy</button>
        <button onClick={() => setSide("sell")} className={cn("flex-1 rounded-lg py-2 text-sm font-bold transition-all", side === "sell" ? "bg-[var(--accent-red)] text-white" : "bg-[rgba(255,68,102,0.1)] text-[var(--accent-red)]")}>Sell</button>
      </div>
      <div className="mt-2 flex flex-wrap gap-2">
        <select aria-label="Order type" value={orderType} onChange={(e) => setOrderType(e.target.value)} className="input-field min-w-24 flex-1">
          <option value="limit">Limit</option>
          <option value="market">Market</option>
        </select>
        <input aria-label="Order amount" value={amount} onChange={(e) => setAmount(e.target.value)} className="input-field min-w-24 flex-1" placeholder="Amount" />
        <button onClick={placeOrder} disabled={submitting} className="btn-primary btn-cefi px-4">Place Order</button>
      </div>
    </GlassPanel>
  );
}
