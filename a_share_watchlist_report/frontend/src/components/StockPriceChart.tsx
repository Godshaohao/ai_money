import { useEffect, useRef } from "react";
import {
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
  createChart,
  createSeriesMarkers
} from "lightweight-charts";
import type { CandlestickData, HistogramData, LineData, Time } from "lightweight-charts";
import type { StockChart } from "../types";
import { isNumber } from "../utils/format";


export function StockPriceChart({ chart }: { chart: StockChart | null }) {
  const chartContainerRef = useRef<HTMLDivElement | null>(null);
  const points = chart?.points ?? [];

  useEffect(() => {
    const container = chartContainerRef.current;
    if (!container || !points.length || typeof ResizeObserver === "undefined") return;

    const nextChart = createChart(container, {
      autoSize: true,
      height: 260,
      layout: {
        background: { color: "#ffffff" },
        textColor: "#4a6473"
      },
      grid: {
        vertLines: { color: "#edf1ea" },
        horzLines: { color: "#edf1ea" }
      },
      rightPriceScale: {
        borderColor: "#d8ddd2",
        scaleMargins: { top: 0.1, bottom: 0.24 }
      },
      timeScale: {
        borderColor: "#d8ddd2",
        timeVisible: false
      },
      crosshair: {
        mode: 1
      }
    });

    const canRenderCandles = Boolean(chart?.quality?.can_render_candlestick);
    const priceSeries = canRenderCandles
      ? nextChart.addSeries(CandlestickSeries, {
          upColor: "#b4483e",
          downColor: "#1f6f68",
          borderUpColor: "#b4483e",
          borderDownColor: "#1f6f68",
          wickUpColor: "#b4483e",
          wickDownColor: "#1f6f68"
        })
      : nextChart.addSeries(LineSeries, {
          color: "#1f6f68",
          lineWidth: 2
        });

    if (canRenderCandles) {
      priceSeries.setData(
        points
          .filter((point) => isNumber(point.open) && isNumber(point.high) && isNumber(point.low) && isNumber(point.close))
          .map((point) => ({
            time: point.date as Time,
            open: point.open as number,
            high: point.high as number,
            low: point.low as number,
            close: point.close as number
          })) as CandlestickData<Time>[]
      );
    } else {
      priceSeries.setData(lineSeriesData(points, "close"));
    }

    const ma5 = nextChart.addSeries(LineSeries, { color: "#b9872f", lineWidth: 1 });
    ma5.setData(lineSeriesData(points, "ma5"));
    const ma20 = nextChart.addSeries(LineSeries, { color: "#476f95", lineWidth: 1 });
    ma20.setData(lineSeriesData(points, "ma20"));

    const volumeSeries = nextChart.addSeries(HistogramSeries, {
      priceFormat: { type: "volume" },
      priceScaleId: "",
      color: "#dbe5dd"
    });
    volumeSeries.priceScale().applyOptions({ scaleMargins: { top: 0.78, bottom: 0 } });
    volumeSeries.setData(volumeSeriesData(points));

    if (chart?.events.length) {
      createSeriesMarkers(
        priceSeries,
        chart.events
          .filter((event) => event.trade_date)
          .map((event) => ({
            time: event.trade_date as Time,
            position: "aboveBar",
            color: event.break_count > 0 ? "#b9872f" : "#b4483e",
            shape: "arrowDown",
            text: `${event.streak_count}板`
          }))
      );
    }

    nextChart.timeScale().fitContent();
    return () => nextChart.remove();
  }, [chart?.events, chart?.quality?.can_render_candlestick, points]);

  return (
    <section className="detail-section chart-panel stock-chart-panel" aria-label="价格复盘图">
      <div className="chart-panel__head">
        <h3>价格复盘图</h3>
        <span>收盘 / MA5 / MA20 / 成交额</span>
      </div>
      {chart?.quality?.notes.length ? (
        <div className="chart-quality" aria-label="价格数据质量">
          {chart.quality.notes.map((note) => (
            <span key={note}>{note}</span>
          ))}
        </div>
      ) : null}
      {points.length ? (
        <div className="stock-chart">
          <div className="stock-chart__engine">
            <div className="stock-chart__engine-head">
              <span>专业图表引擎</span>
              <strong>Lightweight Charts</strong>
            </div>
            <div
              ref={chartContainerRef}
              className="stock-chart__canvas"
              data-testid="stock-review-lightweight-chart"
              aria-label={`${chart?.symbol ?? ""} 价格走势`}
            />
          </div>
          <div className="stock-chart__legend">
            <span><i className="legend-close" />收盘</span>
            <span><i className="legend-ma5" />MA5</span>
            <span><i className="legend-ma20" />MA20</span>
            <strong>{chart?.summary?.latest_date || points[points.length - 1]?.date}</strong>
          </div>
          {chart?.events.length ? (
            <p className="muted-copy">涨停事件标记：{chart.events.slice(0, 3).map((event) => `${event.trade_date} ${event.streak_count}板 炸${event.break_count}`).join("；")}</p>
          ) : null}
        </div>
      ) : (
        <div className="empty-state">{chart?.errors?.join("；") || chart?.freshness?.reason || "暂无价格图数据"}</div>
      )}
    </section>
  );
}

function lineSeriesData(points: StockChart["points"], key: "close" | "ma5" | "ma20"): LineData<Time>[] {
  return points
    .filter((point) => isNumber(point[key]))
    .map((point) => ({
      time: point.date as Time,
      value: point[key] as number
    }));
}

function volumeSeriesData(points: StockChart["points"]): HistogramData<Time>[] {
  return points
    .filter((point) => isNumber(point.amount))
    .map((point, index) => {
      const previousClose = index > 0 ? points[index - 1]?.close : null;
      const isUp = isNumber(previousClose) && isNumber(point.close) ? point.close >= previousClose : true;
      return {
        time: point.date as Time,
        value: point.amount as number,
        color: isUp ? "rgba(180, 72, 62, 0.35)" : "rgba(31, 111, 104, 0.32)"
      };
    });
}
