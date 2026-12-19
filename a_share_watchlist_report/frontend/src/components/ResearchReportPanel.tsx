import type { StockResearch } from "../types";
import {
  asRecord,
  asRecordArray,
  asTextList,
  cleanMarkdownLine,
  markdownSections,
  researchStatusLabel,
  valueText
} from "../utils/format";


export function ResearchReportPanel({ research }: { research: StockResearch | null }) {
  if (!research) {
    return (
      <section className="detail-section research-panel" aria-label="投研复核报告">
        <div className="research-panel__head">
          <h3>投研复核报告</h3>
          <span>加载中</span>
        </div>
      </section>
    );
  }
  const context = asRecord(research.context);
  const summary = asRecord(context.summary);
  const sourceLog = asRecord(context.source_log);
  const sources = Array.isArray(sourceLog.sources) ? sourceLog.sources : [];
  const errors = Array.isArray(sourceLog.errors) ? sourceLog.errors : [];
  const researchSections = asRecord(context.research_sections);
  const sections = markdownSections(research.markdown);

  return (
    <section className="detail-section research-panel" aria-label="投研复核报告">
      <div className="research-panel__head">
        <div>
          <h3>投研复核报告</h3>
          <strong>{valueText(summary.review_state)}</strong>
        </div>
        <span>{research.exists ? "已生成" : "尚未生成"}</span>
      </div>
      <div className="research-quality-grid">
        <div>
          <span>报告质量</span>
          <strong>{research.quality.ok ? "通过" : "待复核"}</strong>
        </div>
        <div>
          <span>来源数量</span>
          <strong>{sources.length}</strong>
        </div>
        <div>
          <span>数据缺口</span>
          <strong>{errors.length}</strong>
        </div>
      </div>
      <ResearchStructuredBlocks sections={researchSections} />
      {research.quality.errors.length ? (
        <ul className="review-list review-list--risk">
          {research.quality.errors.map((item) => (
            <li key={`${item.code ?? item.name}-${item.message}`}>{item.message}</li>
          ))}
        </ul>
      ) : null}
      {sections.length ? (
        <div className="research-markdown">
          {sections.map((section) => (
            <article key={`${section.title}-${section.lines.join("|").slice(0, 32)}`}>
              <h4>{section.title}</h4>
              {section.lines.map((line) =>
                line.startsWith("- ")
                  ? <p className="research-bullet" key={line}>{cleanMarkdownLine(line.slice(2))}</p>
                  : <p key={line}>{cleanMarkdownLine(line)}</p>
              )}
            </article>
          ))}
        </div>
      ) : (
        <div className="empty-state">暂无投研报告 artifact</div>
      )}
    </section>
  );
}


function ResearchStructuredBlocks({ sections }: { sections: Record<string, unknown> }) {
  const theses = asRecordArray(sections.thesis_tracker);
  const catalysts = asRecordArray(sections.catalyst_calendar);
  const charts = asRecordArray(sections.chart_registry);

  if (!theses.length && !catalysts.length && !charts.length) {
    return null;
  }

  return (
    <div className="research-structured" aria-label="结构化投研复核">
      {theses.length ? (
        <section className="research-structured__group">
          <div className="research-structured__head">
            <h4>研究假设追踪</h4>
            <span>Thesis tracker</span>
          </div>
          <div className="research-thesis-list">
            {theses.slice(0, 3).map((item) => (
              <article className="research-thesis" key={valueText(item.id) || valueText(item.title)}>
                <div className="research-thesis__head">
                  <strong>{valueText(item.title)}</strong>
                  <span>{researchStatusLabel(item.status)}</span>
                </div>
                <p>{valueText(item.thesis)}</p>
                <ResearchEvidenceList title="证据" items={asTextList(item.evidence)} />
                <ResearchEvidenceList title="反证" items={asTextList(item.counter_evidence)} />
                <ResearchEvidenceList title="失效条件" items={asTextList(item.invalidation_criteria)} />
              </article>
            ))}
          </div>
        </section>
      ) : null}

      {catalysts.length ? (
        <section className="research-structured__group">
          <div className="research-structured__head">
            <h4>催化日历</h4>
            <span>Observed events</span>
          </div>
          <div className="research-catalyst-list">
            {catalysts.slice(0, 5).map((item) => (
              <article
                className="research-catalyst"
                key={`${valueText(item.date)}-${valueText(item.category)}-${valueText(item.title)}`}
              >
                <div className="research-catalyst__date">
                  <strong>{valueText(item.date) || "无日期"} · {valueText(item.category)}</strong>
                  <span>{researchStatusLabel(item.status)}</span>
                </div>
                <h5>{valueText(item.title)}</h5>
                <p>{valueText(item.evidence)}</p>
                <em>{valueText(item.review_focus)}</em>
              </article>
            ))}
          </div>
        </section>
      ) : null}

      {charts.length ? (
        <section className="research-structured__group">
          <div className="research-structured__head">
            <h4>图表注册表</h4>
            <span>Chart registry</span>
          </div>
          <div className="research-chart-registry">
            {charts.map((chart) => (
              <article className="research-chart-card" key={valueText(chart.id) || valueText(chart.title)}>
                <div>
                  <strong>{valueText(chart.title)}</strong>
                  <span>{valueText(chart.chart_type)}</span>
                </div>
                <b>{researchStatusLabel(chart.status)}</b>
                <p>{valueText(chart.purpose)}</p>
                <small>{asTextList(chart.source_names).join("，") || "暂无来源"}</small>
                {valueText(chart.gap_reason) !== "-" ? <em>{valueText(chart.gap_reason)}</em> : null}
              </article>
            ))}
          </div>
        </section>
      ) : null}
    </div>
  );
}


function ResearchEvidenceList({ title, items }: { title: string; items: string[] }) {
  return (
    <div className="research-evidence">
      <span>{title}</span>
      {items.length ? (
        <ul>
          {items.slice(0, 3).map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      ) : (
        <p>暂无</p>
      )}
    </div>
  );
}
