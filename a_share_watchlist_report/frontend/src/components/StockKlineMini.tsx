import { useEffect, useRef } from "react";
import { CandlestickSeries, ColorType, LineSeries, createChart } from "lightweight-charts";
import type { StockDetailResponse } from "../marketApi";

function toIsoDate(d: number): string {
  const s = String(d);
  return `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6, 8)}`;
}

export function StockKlineMini({ bars }: { bars: StockDetailResponse["bars"] }) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el || bars.length === 0) return;

    const chart = createChart(el, {
      width: el.clientWidth || 520,
      height: 240,
      layout: {
        background: { type: ColorType.Solid, color: "#121918" },
        textColor: "#a9b8b1"
      },
      grid: {
        vertLines: { color: "#1e2a27" },
        horzLines: { color: "#1e2a27" }
      },
      timeScale: { borderColor: "#2b3933" },
      rightPriceScale: { borderColor: "#2b3933" }
    });

    const candle = chart.addSeries(CandlestickSeries, {
      upColor: "#e56d67",
      downColor: "#54bf88",
      borderUpColor: "#e56d67",
      borderDownColor: "#54bf88",
      wickUpColor: "#e56d67",
      wickDownColor: "#54bf88"
    });
    candle.setData(
      bars.map((b) => ({
        time: toIsoDate(b.trade_date),
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close
      }))
    );

    const ma20Pts = bars
      .filter((b) => b.ma20 != null)
      .map((b) => ({ time: toIsoDate(b.trade_date), value: b.ma20 as number }));
    if (ma20Pts.length > 0) {
      const ma20Series = chart.addSeries(LineSeries, { color: "#e6af44", lineWidth: 1 });
      ma20Series.setData(ma20Pts);
    }

    chart.timeScale().fitContent();

    const onResize = () => {
      if (containerRef.current) {
        chart.applyOptions({ width: containerRef.current.clientWidth || 520 });
      }
    };
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.remove();
    };
  }, [bars]);

  return <div ref={containerRef} className="mk-kline-box" />;
}
