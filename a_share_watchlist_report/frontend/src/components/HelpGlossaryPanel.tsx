import { useMemo, useState } from "react";
import { BookOpen, Search } from "lucide-react";

type HelpCategory =
  | "ALL"
  | "QUICKSTART"
  | "DAILY_TECH"
  | "INTRADAY"
  | "RISK_MARGIN"
  | "QUANT_LINKAGE"
  | "BACKTEST";

type GlossaryItem = {
  id: string;
  category: Exclude<HelpCategory, "ALL">;
  title: string;
  alias?: string;
  badge?: string;
  badgeTone?: "good" | "bad" | "warn" | "info";
  formula?: string;
  meaning: string;
  howToRead: string;
  pitfall?: string;
};

const CATEGORIES: Array<{ key: HelpCategory; label: string }> = [
  { key: "ALL", label: "全部百科" },
  { key: "QUICKSTART", label: "上手路径与标记速查" },
  { key: "DAILY_TECH", label: "日线指标与CYQ筹码" },
  { key: "INTRADAY", label: "分时微观与日内策略" },
  { key: "RISK_MARGIN", label: "情绪·两融与重大预警" },
  { key: "QUANT_LINKAGE", label: "Alpha·Beta与板块联动" },
  { key: "BACKTEST", label: "10大约束回测策略" }
];

const BADGE_LEGEND: Array<{ tag: string; color: string; scope: string; desc: string }> = [
  { tag: "承", color: "#fb7185", scope: "分时策略", desc: "回踩 VWAP 均价线获支撑并放量收复，顺势低吸观察点（无未来函数）" },
  { tag: "突", color: "#fb7185", scope: "分时策略", desc: "ORB 开盘突破：放量突破前15分钟高点且均价线向上" },
  { tag: "强", color: "#fb7185", scope: "分时策略", desc: "水下弱转强：早盘深水洗盘后放量翻红站上均价且 CVD 转正" },
  { tag: "蓄", color: "#fb7185", scope: "分时策略", desc: "高位缩量蓄势（High-Tight Flag）：冲高后不破均价且极度缩量横盘，自动屏蔽均值回归假高抛" },
  { tag: "吸", color: "#fb7185", scope: "分时策略", desc: "底仓低吸点：触及 VWAP-2σ 后形成分时双底/底背离并站回5分均线" },
  { tag: "抛", color: "#38bdf8", scope: "分时策略", desc: "底仓高抛点：急拉触及 VWAP+2σ 极值带后动能/净量转弱（涨超7.2%熔断禁用）" },
  { tag: "阻", color: "#c084fc", scope: "跨周期", desc: "CYQ 阻力共振：分时急拉逼近日线 CYQ 上方核心套牢峰后遇阻回落" },
  { tag: "支", color: "#c084fc", scope: "跨周期", desc: "日线支撑共振：分时急杀回踩日线 MA20 / BOLL下轨 / CYQ主峰企稳" },
  { tag: "破", color: "#f59e0b", scope: "分时风控", desc: "放量跌破 ORB 前15分钟低点且受均价压制" },
  { tag: "弱", color: "#f59e0b", scope: "分时风控", desc: "均价下方弱势运行，反抽均价不过再次回落" },
  { tag: "封 / 回封", color: "#e56d67", scope: "分时盘口", desc: "首次触及涨停封板 / 炸板后再次放量回封" },
  { tag: "炸", color: "#54bf88", scope: "分时盘口", desc: "涨停板打开回落，注意封单衰减与承接力度" },
  { tag: "冲 / 砸 / 量", color: "#f0b949", scope: "分时异动", desc: "冲=5分钟脉冲急拉；砸=放量急砸；量=巨量零波动代理预警（非L2实锤）" },
  { tag: "重顶背 / 顶背", color: "#c084fc", scope: "日线背离", desc: "右窗冻结确认（Left=5,Right=2）：价格新高但 MACD/RSI/量能走弱" },
  { tag: "重底背 / 底背", color: "#38bdf8", scope: "日线背离", desc: "右窗冻结确认：价格新低但 MACD/RSI 动能抬升" },
  { tag: "天量 / 破位", color: "#f59e0b", scope: "日线结构", desc: "天量=高位放巨量阴线/长上影滞涨；破位=放量跌破 MA20/MA60 生命线" },
  { tag: "支点", color: "#38bdf8", scope: "日线结构", desc: "口袋支点：站稳均线且当日阳线成交量超过近10日最大阴线量" },
  { tag: "核 / 跌", color: "#54bf88", scope: "日线事件", desc: "核=一字跌停核按钮（无流动性）；跌=普通跌停" },
  { tag: "融警", color: "#c084fc", scope: "两融风险", desc: "近5日融资余额逆势净增但股价大跌破 MA20，存在杠杆盘踩踏风险" },
  { tag: "BOS↑ / ↓", color: "#fb7185", scope: "5m结构", desc: "Break of Structure：5分钟实体突破已确认波峰/波谷，标志原有趋势结构顺势延续" },
  { tag: "CHoCH↑ / ↓", color: "#c084fc", scope: "5m反转", desc: "Change of Character：5分钟首次逆向破坏前一波段高低点，提示短线趋势性质反转" },
  { tag: "三买 / 三卖", color: "#38bdf8", scope: "5m中枢", desc: "缠论类三买/三卖：离开中枢后回踩上沿 ZG 不破企稳 / 跌破后反抽下沿 ZD 不过" },
  { tag: "洗盘扫 / 诱多扫", color: "#f0b949", scope: "5m流动性", desc: "Liquidity Sweep：影线瞬间刺破前低/前高但收盘实体拉回，经典扫损洗盘或假突破诱多" }
];

const GLOSSARY_ITEMS: GlossaryItem[] = [
  // ===== QUICKSTART =====
  {
    id: "workflow-4step",
    category: "QUICKSTART",
    title: "推荐四步复盘与盯盘流程",
    badge: "上手必看",
    badgeTone: "good",
    meaning: "把“先看大环境 → 再看主线板块 → 再查个股筹码/归因 → 最后看分时节奏”固化为标准顺序，避免盲目追高。",
    howToRead:
      "1) 先看「情绪与亏钱效应」与「重大预警与两融」：确认亏钱效应指数是否 < 45、维持担保比例是否安全、有无指数-广度顶背离；2) 看「板块轮动」与下方联动热力图：找出高凝聚度、强共振主线及先锋龙；3) 点开目标个股看「日线 Pro + CYQ + Alpha/Beta + 两融」：避开全员深套、顶背离和融资踩踏股；4) 盘中用「盘中实时雷达」与「分时 V3」跟踪 ORB/VWAP 承接与五档封单。",
    pitfall: "本系统全部指标与标记均为客观量化研究工具，不构成实盘投资建议或自动下单指令；所有策略均需遵守 A 股 T+1 与真实摩擦成本。"
  },
  {
    id: "causal-no-repaint",
    category: "QUICKSTART",
    title: "无未来函数（零重绘 / Causal）原则",
    alias: "Non-Repainting / Point-in-Time",
    badge: "核心纪律",
    badgeTone: "info",
    meaning: "在时间点 t 产生的信号，只能使用 <= t 已发生的真实数据，绝不能偷看后面的收盘价、全天最高最低点或未来除权因子。",
    howToRead:
      "分时策略采用逐分钟前向状态机，一旦在某分钟触发标记，后续行情怎么走都不会消失或漂移；日线背离采用左5根+右2根收盘确认的分形机制（Right=2 冻结），彻底杜绝通达信常见 ZIG 指标“盘后百发百中、盘中反复消失”的假象。",
    pitfall: "信号账本中的「→收盘 +X%」仅用于事后客观复盘统计，绝不参与信号触发。"
  },
  {
    id: "qfq-vs-hfq",
    category: "QUICKSTART",
    title: "前复权 (QFQ) vs 后复权 (HFQ)",
    alias: "Adjusted Price",
    badge: "基础概念",
    badgeTone: "info",
    formula: "前复权价 = 原始价 × 当日后复权因子 / 最新后复权因子",
    meaning: "分红送转会导致股价除权缺口。前复权保持最新收盘价与实盘一致并向下调整历史价格；后复权保持上市首日价格不变并向上累乘。",
    howToRead:
      "日线 K 线图、均线 MA、BOLL、MACD、CYQ 筹码全部基于统一连续前复权序列计算，因此均线与当前实盘价格严格对齐；底层数据库同时保留原始不复权行情与独立复权因子表，供回测无偏差计算收益。",
    pitfall: "切忌把后复权均线直接画在未复权价格上（会出现股价 7 元但均线 24 元的错位）。"
  },

  // ===== DAILY_TECH =====
  {
    id: "ma-boll",
    category: "DAILY_TECH",
    title: "均线系统 (MA5/10/20/60) 与布林带 BOLL(20,2)",
    alias: "Moving Average & Bollinger Bands",
    formula: "中轨 = MA20；上/下轨 = MA20 ± 2 × Std(Close, 20)",
    meaning: "MA5/10 反映短线强势节奏，MA20 是波段生命线，MA60 是中期牛熊分界；布林带用 2 倍标准差刻画价格波动通道。",
    howToRead:
      "多头排列（MA5 > MA10 > MA20 > MA60）代表趋势健康；布林带极度收口（低波动蓄势）后放量向上开口往往对应主升启动；跌破下轨后迅速收回常伴随短线超卖反抽。",
    pitfall: "单边下跌趋势中，股价会沿布林下轨连续钝化下跌，不可单纯因触及下轨盲目抄底。"
  },
  {
    id: "macd-kdj-rsi",
    category: "DAILY_TECH",
    title: "MACD / KDJ / RSI 动量与超买超卖副图",
    alias: "Momentum Oscillators",
    formula: "MACD: DIF=EMA12-EMA26, DEA=EMA9(DIF), 柱=2×(DIF-DEA)；KDJ(9,3,3)；RSI(6,12,24)",
    meaning: "MACD 刻画中短期趋势动能与零轴多空分界；KDJ 与 RSI 刻画短期价格相对强弱与超买/超卖极值。",
    howToRead:
      "MACD 零轴上方金叉+红柱放大偏多，高位死叉或绿柱放大偏弱；KDJ 中 J<0 或 RSI6<25 代表短线超卖情绪宣泄，J>100 或 RSI6>80 代表短线过热；最核心用法是结合价格高低点观察「顶背离/底背离」。",
    pitfall: "强势主升妖股的 KDJ/RSI 会在高位长期钝化，不能仅凭 RSI>80 逆势做空/卖飞主升浪。"
  },
  {
    id: "cyq-chips",
    category: "DAILY_TECH",
    title: "CYQ 日线筹码分布火焰图",
    alias: "Cost Distribution / Winner Ratio / POC",
    badge: "核心特色",
    badgeTone: "good",
    formula: "每日按真实换手率衰减历史筹码，并将当日新成交按三角分布铺在 [Low, High] 区间（160日窗口）",
    meaning: "估算当前市场上所有流通筹码的持仓成本分布，定位“获利盘有多少、套牢盘压在哪里”。",
    howToRead:
      "• 获利盘比例：高于 80% 属多头强势锁仓，低于 15% 说明近乎全员水下套牢；\n• 主峰 POC：全市场筹码最密集的成本价；\n• 上方核心套牢峰：现价上方最大的筹码阻力位，股价反抽至此极易遭遇解套抛压；\n• 90%/70% 集中度：数值越小（如 < 12%）说明筹码高度集中（主力控盘或充分换手），发散（> 25%）说明筹码凌乱。",
    pitfall: "CYQ 基于日换手率模型估算，对大宗交易、限售股解禁或极端庄股对倒存在近似误差，需结合成交量与均线共振研判。"
  },
  {
    id: "daily-divergence",
    category: "DAILY_TECH",
    title: "日线多维背离与结构重大信号",
    alias: "MACD / RSI / Volume Divergence & Pocket Pivot",
    badge: "防踏空/防见顶",
    badgeTone: "warn",
    meaning: "利用无未来函数确认分形，对比前后两个波峰/波谷的价格与指标方向是否背道而驰，并结合量价结构发出重大警示。",
    howToRead:
      "• 顶背离 / 重顶背：价格创阶段新高，但 MACD DIF、RSI12 或 5日均量明显走低（两项以上同时触发升级为「重顶背」高危警报）；\n• 底背离 / 重底背：价格创新低但动能指标抬升，提示下跌动能衰竭；\n• 高位天量滞涨：20日涨超22%后放量≥2.3倍均量却收阴/长上影；\n• 口袋支点（支点）：站稳 MA10/MA20 且阳线量能压过近10日最大阴线量，常标志机构启动。",
    pitfall: "背离是“动能衰减预警”而非绝对反转日，最强趋势里可能出现二次甚至三次背离，须配合均线破位确认。"
  },

  // ===== INTRADAY =====
  {
    id: "vwap-bands-vp",
    category: "INTRADAY",
    title: "VWAP 均价线、±2σ 动态通道与日内筹码峰 (POC/VA70)",
    alias: "Intraday Volume Profile",
    badge: "分时核心",
    badgeTone: "info",
    formula: "VWAP = 累计成交额 / 累计成交量；±2σ = VWAP ± 2 × 成交量加权标准差",
    meaning: "VWAP（黄线）代表当日所有交易者的平均持仓成本；±2σ 通道刻画日内偏离极值；右侧横向柱图（Volume Profile）展示每个价位的成交堆积。",
    howToRead:
      "• 均价线上方占比 > 65% 且收盘站稳均价 = 多头控盘；\n• 当日套牢盘占比（红柱）：成交价高于现价的成交量比例，若 > 75% 且收盘低于均价，次日早盘解套抛压沉重；\n• 价格脉冲刺穿 +2σ 极值带且量能/CVD 衰减 = 常见钓鱼线诱多与底仓高抛观察点；VA70 为当日 70% 成交集中的价值中枢。",
    pitfall: "极强涨停股会一直运行在 VWAP 与 +1σ 上方，切忌在涨幅 > 6% 或封板加速时机械按 +2σ 高抛导致 T 飞。"
  },
  {
    id: "smart-q-cvd-sessions",
    category: "INTRADAY",
    title: "聪明钱比值 Q、累计净量 CVD 与四时段节奏",
    alias: "Smart Money Q / CVD Proxy / APM",
    formula: "分钟信息强度 S = |涨跌幅| / √成交量；Q = 前20%高S分钟成交均价 / 全天VWAP；CVD = Σ sign(ΔP) × Vol",
    meaning: "源自开源金工经典因子：衡量“推升效率最高的资金”是在低位悄悄吸筹还是在高位急拉派发，并拆解全天四个关键时段。",
    howToRead:
      "• Q ≤ 0.996：低位承接/吸筹倾向；Q ≥ 1.004：高位活跃/派发风险；\n• CVD（副图切换）：累计有符号量能，若早盘拉升价涨但该时段 CVD 为负（价涨净量缩）属典型诱多派发；\n• 四时段拆解：开盘30分（情绪宣泄）→ 早盘中段（主攻/钓鱼）→ 午盘开局（资金态度）→ 尾盘定势（抢筹/出货）。",
    pitfall: "1 分钟级别 CVD 与「疑似巨量零波动（量）」均为免费行情代理特征，无法替代付费 Level-2 逐笔委托/撤单实锤。"
  },
  {
    id: "intraday-6-strategies",
    category: "INTRADAY",
    title: "6 大无未来函数日内策略标记与做 T 约束",
    alias: "ORB / VWAP Pullback / T+0 / CYQ Resonance",
    badge: "实战标记",
    badgeTone: "good",
    meaning: "将实战最常用的分时拐点规则编码为严格因果状态机，同时区分「新开仓观察」与「底仓 T+0 差价」。",
    howToRead:
      "• S1 回踩均价 (承)：强股回踩 VWAP 后放量收复；\n• S2 ORB 突破/破位 (突/破)：突破或跌破 09:30–09:45 开盘区间；\n• S3 乖离背离做T (抛/吸)：触及 ±2σ 叠加 1m MACD/CVD 背离触发高抛或双底低吸；\n• S4 弱转强/反抽不过 (强/弱)：水下翻红站均价 vs 均价压制反抽失败；\n• S5 日线 CYQ 共振 (阻/支)：分时打到日线 CYQ 套牢峰或 MA20/BOLL 支撑位共振；\n• S6 涨停状态 (封/炸/回封) + 五档盘口委比/封成比。",
    pitfall: "A 股实行 T+1（无底仓无法当日先买后卖），且双向佣金+卖出印花税+滑点约占 0.18%；日内振幅 < 2.5% 时频繁做 T 往往得不偿失。"
  },

  {
    id: "structure-5m-smc-chan",
    category: "INTRADAY",
    title: "5分钟价格结构（SMC BOS/CHoCH/FVG + 缠论中枢/三买三卖）",
    alias: "5m/15m Price Action & Market Structure",
    badge: "中观桥梁",
    badgeTone: "good",
    formula: "右窗冻结分形(Left=3,Right=2) → HH/HL/LH/LL → 中枢[ZD=max(L), ZG=min(H)]；FVG: Low[i] > High[i-2]",
    meaning: "连接 1 分钟分时与日线 K 线的核心中观周期（单次覆盖近 6~13 个交易日 5m K 线，支持切 15m/30m/60m），提前 1~3 天识别主力结构拐点。",
    howToRead:
      "• BOS↑/↓：顺势结构延续；CHoCH↑/↓：趋势性质反转（下跌中首次站上前波峰 LH 为转多预警，上涨中跌破前波谷 HL 为转空预警）；\n• 缠论中枢 [ZD, ZG]：最近连续重叠波段形成的震荡箱体，上破后回踩 ZG 不破为「类三买」，跌破后反抽 ZD 不过为「类三卖」；\n• FVG 缺口与 Sweep 扫损：未回补看涨 FVG 常作回踩支撑，下扫前低收回长下影为洗盘吸筹，上扫前高回落长上影为诱多假突破；\n• 5m MACD/RSI 顶底背离：比日线更快、比 1m 更稳的波段拐点提示。",
    pitfall: "5 分钟结构仍属于短线中观周期，强主升/主跌浪中请务必结合日线 CYQ 筹码位置与全市场亏钱效应做多周期共振过滤。"
  },
  // ===== RISK_MARGIN =====
  {
    id: "loss-effect-akill",
    category: "RISK_MARGIN",
    title: "亏钱效应指数 (0–100) 与 A 杀事件",
    alias: "Loss Effect Index & A-Kill",
    badge: "情绪风向标",
    badgeTone: "bad",
    meaning: "专门量化短线高位接力的亏钱烈度，避免在退潮核按钮周期里逆势接飞刀。",
    howToRead:
      "综合 A 杀扩散比例、A 杀平均回撤深度、强势股跌停/一字核按钮数量、昨日涨停次日平均收益、连板高度断层 5 个维度合成 0–100 分：\n• < 25 强正反馈；25–45 温和分歧；45–65 高位承压；65–80 重度亏钱效应；≥ 80 极端冰点核按钮。\n• A 杀定义：近期连板/强势大涨股在 5 日内剧烈回撤或连续跌停。",
    pitfall: "亏钱效应达到 75+ 极端冰点时，追高极易大面，但同时也应留意次日/隔日情绪见底后的冰点修复首板机会。"
  },
  {
    id: "margin-risk",
    category: "RISK_MARGIN",
    title: "融资盘风险、平均维持担保比例与深套踩踏榜",
    alias: "Margin Financing & Leverage Crowding",
    badge: "杠杆风控",
    badgeTone: "bad",
    formula: "杠杆拥挤度 = 融资余额 / 流通市值；融资买入占比 = 融资买入额 / 总成交额",
    meaning: "融资盘是 A 股最大的场内杠杆资金，牛市助涨、跌势助跌，高杠杆一旦被套易触发被动平仓多杀多。",
    howToRead:
      "• 官方平均维持担保比例（全市场安全垫）：正常 245%–280%，跌破 235% 安全垫收窄，跌破 215% 需防系统性强平踩踏；\n• 全市场融资买入占成交额 > 10% 或 60日 Z-Score > 1.8σ 提示杠杆情绪过热；5日净流出 > 200 亿提示去杠杆撤退；\n• 个股「融资逆势深套踩踏榜」：专抓近 5 日融资余额逆势净增加、但股价大跌且破 MA20 的高危标的；个股融资占流通市值 > 8% 为极度拥挤。",
    pitfall: "沪深交易所个股两融明细为官方 T+1 早盘发布，系统已显式标注「两融日期」，阅读时请注意 1 个交易日的官方披露滞后。"
  },
  {
    id: "index-breadth-div",
    category: "RISK_MARGIN",
    title: "全市场指数-广度背离预警",
    alias: "Index vs Breadth Divergence",
    meaning: "对比沪深 300 指数 5 日涨跌与全市场站上 MA20 个股占比的变化方向，揭穿“权重护盘、题材失血”的假象。",
    howToRead:
      "• 顶背离（赚指数不赚钱）：沪深300上涨但 MA20 广度显著下滑 ≥6%，短线赚钱难度骤增；\n• 情绪先行底背离：指数回调但 MA20 广度与昨日涨停次日收益率先翻正回暖，往往领先大盘见底。",
    pitfall: "需结合成交额（是否地量/天量）与两融流向共同确认。"
  },

  // ===== QUANT_LINKAGE =====
  {
    id: "alpha-beta-capm",
    category: "QUANT_LINKAGE",
    title: "CAPM 阿尔法 (Alpha)、贝塔 (Beta) 与上下行 Beta",
    alias: "α / β / β⁺ / β⁻ / IVol / IR",
    badge: "机构归因",
    badgeTone: "info",
    formula: "R_stock = α + β × R_bench + ε；IVol = Std(ε)×√252；IR = α_ann / IVol",
    meaning: "用 60日/120日滚动 OLS 回归把股票收益拆成“跟随大盘/板块赚的钱 (Beta)”和“自身独立超额收益 (Alpha)”。",
    howToRead:
      "• 年化 Alpha > +15% 且 R² 偏低 = 独立走强的真 Alpha 标的；\n• Beta > 1.3 = 高弹性进攻股，< 0.7 = 低波防御股；\n• 上行 β⁺ vs 下行 β⁻（黄金不对称指标）：β⁺ 明显大于 β⁻（如 2.3 vs 0.45）=「跟涨不跟跌」顶级强势结构；反之 β⁺ < β⁻ =「跟跌不跟涨」弱势陷阱；\n• 信息比率 IR：剔除大盘后每单位独立波动换取的超额收益，IR > 1.5 说明趋势质量极佳。",
    pitfall: "单只妖股暴涨暴跌阶段年化 Alpha 数值会被短期线性外推放大，应同时看特质波动率 IVol 与 CYQ 筹码位置。"
  },
  {
    id: "pca-absorption-ratio",
    category: "QUANT_LINKAGE",
    title: "板块 PCA 吸收比例 (Absorption Ratio, AR)",
    alias: "Systemic Risk / Kritzman (2010)",
    badge: "系统性风控",
    badgeTone: "warn",
    formula: "AR = 前 20% 主成分特征值之和 / Top20 活跃行业总方差（60日满秩协方差矩阵）",
    meaning: "金融工程经典系统性风险指标：度量全市场行业板块被少数宏观驱动因子“绑架”齐涨齐跌的程度。",
    howToRead:
      "• AR 飙升且 Z-Score ≥ +1.5σ：说明全市场板块高度同质化（极端抱团或流动性恐慌齐跌），分散持仓失效，系统脆弱性飙升；\n• AR 处于低位（< 65%）且均值相关不高：说明行业各自独立轮动，正是深挖高 Alpha 主线题材的黄金环境。",
    pitfall: "高 AR 只反映“同质化紧绷程度”，本身不区分齐涨还是齐跌，必须结合大盘趋势与亏钱效应方向判断。"
  },
  {
    id: "sector-cohesion-leadlag",
    category: "QUANT_LINKAGE",
    title: "板块联动热力矩阵、内部凝聚度与领先先锋龙 (Lead-Lag)",
    alias: "Cohesion Index & Cross-Correlation",
    formula: "Lead-Lag = Corr(R_stock[t-1], R_board[t]) - Corr(R_stock[t], R_board[t-1])",
    meaning: "从三个角度透视资金轮动：跨板块共振/跷跷板、板块内部合力真伪、以及谁先启动带动板块。",
    howToRead:
      "• 热力矩阵：深红（Corr ≥ 0.72）为同涨同跌的产业链共振簇；蓝色负相关（Corr ≤ -0.15）为跷跷板资金互抽组（如金融银行 vs 科技制造）；\n• 内部凝聚度（0–100）：高凝聚度（>70）说明板块普涨合力强，低凝聚度说明仅少数权重拉指数；\n• 先锋龙 Lead-Lag：显著为正说明个股昨日异动领先于板块次日上涨，具备辨识度与带动性。",
    pitfall: "成分股快照为当前最新静态归属，短周期 12 日内测算有效，不应用于多年前的历史成分归因。"
  },

  {
    id: "realtime-prob-forecast",
    category: "INTRADAY",
    title: "实时盘口微价格（Stoikov Microprice）与三概率预测",
    alias: "Regime-Adaptive Online Forecast",
    badge: "实时预测",
    badgeTone: "good",
    formula: "Microprice = (P_bid × V_ask + P_ask × V_bid) / (V_bid + V_ask)；Logistic 输出 P(Up) / P(LimitUp) / P(Fade)",
    meaning: "基于当前已发生的分时结构（是否处于高位缩量蓄势、VWAP偏离、CVD 净量、5分钟动量、外盘比与五档加权委比）实时计算条件概率，而不输出拍脑袋的目标价。",
    howToRead:
      "• 状态机自动区分四种盘口态：主升趋势加速、高位缩量蓄势（防误杀强势股）、震荡均值回归、冲高回落派发；\n• Stoikov 微价格高于现价（+bp）说明买一厚、卖一薄，短期微结构偏向抬价；\n• P(Up) 衡量未来 30 分钟至收盘延续走强的条件概率，P(LimitUp) 衡量盘中冲板/封板概率，P(Fade) 衡量钓鱼冲高回落风险。",
    pitfall: "条件概率会随后续新成交量价实时刷新，属于在线微观特征评估，不代表确定性涨跌承诺。"
  },
  {
    id: "dragon-lifecycle-engine",
    category: "QUANT_LINKAGE",
    title: "历史真龙启动与分歧识别引擎 V2.0（同层无偏对标 · 14维因果）",
    alias: "Dragon Launch & Divergence Lifecycle V2",
    badge: "龙头系统V2",
    badgeTone: "good",
    formula: "1板仅比历史1板 / 2板比2板 / 3板比3板 / 20cm比20cm；14维融合空间身位+情绪周期+大盘逆势+行业助攻+低价基因+监管异动红线",
    meaning: "彻底消除跨连板层级的分母错配通胀，基于本地 6 年全市场真实数据量化评估 60% 客观量价与生态维度，并拆出四维客观画像（周期穿越、身位板块、筹码低价、监管红线余量）。",
    howToRead:
      "• 潜在龙头启动榜：重点看「真实同层 Lift」与「次日晋级率」，结合上方「周期环境条」（冰点/退潮末期最易生穿越龙，高潮普涨期成龙率骤降 32%）与展开后的四维画像；\n• 龙头分歧诊断榜：结合距全市场最高板身位差、大盘是否普跌引发被动分歧与监管红线余量，输出良性换手/多空博弈/派发见顶结论与次日 9:25 竞价计划；\n• 严格因果隔离：自动屏蔽查询日前 16 日内历史样本，杜绝未来结果泄漏。",
    pitfall: "本引擎仅覆盖真龙成因中可量化的约 60% 客观维度；决定 7 板/11 板大妖的剩余 40%（政策级别、并购重组/产业奇点、龙虎榜游资席位与减持/问询函）必须通过联机核查补齐。"
  },
  {
    id: "analog-knn-forecast",
    category: "QUANT_LINKAGE",
    title: "历史相似形态 K-NN 实证预测扇形带（T+1 / T+3 / T+5）",
    alias: "Historical Analog Empirical Fan Chart",
    badge: "纯Rust检索",
    badgeTone: "info",
    formula: "7 维标准化特征（1/5/20日涨幅、5日量比、20日回撤、换手率、市场亏钱效应）→ Rayon 并行检索全市场近 3 年最相似 Top-50 历史样本",
    meaning: "以严格因果的客观历史分布替代黑箱单点预测：找到过去 3 年全市场在相似走势、量能和情绪温度下走过的 50 只股票，直接呈现它们后续 T+1 / T+3 / T+5 的真实收益分位数。",
    howToRead:
      "• 扇形图浅带为 P10~P90 极值区间，深带为 P25~P75 四分位区间，折线为中位数路径 P50；\n• 重点对比「胜率」「大肉概率 (≥+7%)」与「大面概率 (≤-7%)」的盈亏比不对称性；\n• 下方 Top 8 相似案例全部可点击核查，确保每一条概率统计都有真实历史锚点。",
    pitfall: "K-NN 自动排除查询日及同股票近 30 日以防泄漏；历史相似不代表未来必然重演，突发政策或公告可能改变演化路径。"
  },

  // ===== BACKTEST =====
  {
    id: "bt-constraints",
    category: "BACKTEST",
    title: "A 股真实约束回测引擎规范（Rust + Rayon）",
    badge: "回测底座",
    badgeTone: "info",
    meaning: "所有 10 大策略在同一套严格 A 股微观交易规则下公平同屏竞技，拒绝“收盘价理想化回测”的纸面暴利。",
    howToRead:
      "• 强制 T+1：T 日触发信号，T+1 开盘价撮合买入，至少持有至 T+1+H 收盘；\n• 真实涨跌停拦截：T+1 一字涨停自动拦截计入未成交（报告真实成交率 Fill Rate），到期日一字跌停自动顺延至打开日卖出；\n• 保留退市股防幸存者偏差，扣除显式双边佣金+卖出印花税+滑点（单次往返摩擦约 0.25%–0.30%）；\n• 同时拆出「样本内 IS (<2024)」与「样本外 OOS (≥2024)」检验策略是否过拟合。",
    pitfall: "高胜率若建立在极低成交率（如排板几乎买不到）或过拟合参数上则不具实战意义，请重点对比 OOS 样本外盈利因子与夏普比率。"
  },
  {
    id: "bt-ultrashort-5",
    category: "BACKTEST",
    title: "5 大实证超短战法（9:25 竞价严格因果触发 · H=1 隔日超短）",
    alias: "20cm Panic / Bull Crash / Ice-Point / Zhaban W2S / First-Yin",
    badge: "超短实证",
    badgeTone: "good",
    formula: "T日收后锁定候选池 → T+1 9:25 集合竞价开盘涨跌幅落入触发窗且非一字板 → T+1开盘撮合 → T+2收盘卖出(扣0.275%摩擦)",
    meaning: "基于 2020–2026 全市场实证检验筛选出的 5 大隔日超短战法，同步接入「策略回测竞技场」与「盘中实时雷达 · 超短战法池」。",
    howToRead:
      "1) 20cm 创业板强势股恐慌低开反抽（全周期 PF=1.31 / OOS PF=1.32）：MA60多头+涨停基因的300标的，昨跌≥5%且今竞价恐慌低开[-6%,-1.5%]，赔率最高；\n" +
      "2) 多头趋势急杀隔夜错杀反抽（PF=1.12 / OOS 1.10）：20日涨幅前30%多头股急跌≥6%后次日低开[-5%,-1%]；\n" +
      "3) 情绪冰点强势股反核低吸（PF=1.11 / OOS 1.09）：全市场亏钱效应≥55或上涨占比≤25%时，多头涨停基因股次日低开反核；\n" +
      "4) 炸板次日竞价弱转强（PF=1.04 / OOS 1.09）：昨日真炸板充分换手，次日 9:25 超预期高开[+1.5%,+6.0%]确认承接；\n" +
      "5) 真·连板龙头首阴反核承接：严格2板以上龙头首次断板+次日低开，作为强情绪周期游资高标基准对照。",
    pitfall: "本机 6 年实证同时证伪了“尾盘追光头阳线隔夜卖”（20,946笔胜率仅26.5%、PF=0.44）和“首阴尾盘直接抄底”（PF=0.63），雷达已对尾盘无板急拉反向发出「尾盘急拉警示」。"
  },
  {
    id: "bt-10-strategies",
    category: "BACKTEST",
    title: "10 大开源经典回测策略一览",
    alias: "RSRS / RPS / VCP / Rotation / Pullback / Relay",
    meaning: "覆盖择时、行业轮动、中线主升启动、短线低吸反转与打板接力五大流派，支持叠加「亏钱效应闸门」对比过滤效果。",
    howToRead:
      "1) 光大金工 RSRS 修正斜率择时：用最高/最低价回归斜率的标准分×R² 判断大盘阻力支撑切换；\n" +
      "2) 行业板块 R² 加权斜率轮动：选 20 日对数价格斜率 × 拟合度 R² 最高的强趋势行业；\n" +
      "3) 陶博士 RPS + 口袋支点：全市场强相对强度（RPS 高分位）叠加放量反包支点；\n" +
      "4) Minervini VCP 波动收缩突破：多段振幅逐级收窄+地量窒息后放量突破枢轴点；\n" +
      "5) 涨停回马枪 / 龙头首阴低吸：近期涨停强势股首次缩量回调不破关键均线；\n" +
      "6) 5日超跌缩量反转：情绪宣泄后的短线均值回归；\n" +
      "7) 强势趋势回踩低吸：多头排列中缩量回踩 MA10/MA20；\n" +
      "8) 放量20日新高突破：突破 20 日箱体高点且量比显著放大；\n" +
      "9) 首板接力（一进二）& 10) 二板接力（二进三）：严格受一字板拦截与退潮闸门检验的短线连板接力策略。",
    pitfall: "历史回测结果仅反映过往统计规律，实盘中应重点结合「最大亏钱效应阈值」过滤器，在重度亏钱效应周期主动空仓防守。"
  }
];

export function HelpGlossaryPanel() {
  const [category, setCategory] = useState<HelpCategory>("ALL");
  const [query, setQuery] = useState("");

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return GLOSSARY_ITEMS.filter((item) => {
      if (category !== "ALL" && item.category !== category) return false;
      if (!q) return true;
      const hay = `${item.title} ${item.alias ?? ""} ${item.formula ?? ""} ${item.meaning} ${item.howToRead} ${item.pitfall ?? ""}`.toLowerCase();
      return hay.includes(q);
    });
  }, [category, query]);

  const filteredBadges = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return BADGE_LEGEND;
    return BADGE_LEGEND.filter((b) => `${b.tag} ${b.scope} ${b.desc}`.toLowerCase().includes(q));
  }, [query]);

  return (
    <div className="mk-stack">
      <section className="mk-panel">
        <div className="mk-panel__head">
          <div>
            <h2 style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <BookOpen size={18} />
              <span>工作台使用帮助 · 策略原理、金融名词与常用指标百科</span>
            </h2>
            <p className="mk-muted">
              覆盖本工作台全部日线/分时指标、图上标记徽章含义、两融风控阈值、CAPM Alpha/Beta、板块 PCA 吸收率与 10 大回测策略说明。
            </p>
          </div>
          <div className="mk-help-search">
            <Search size={14} />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="搜索指标、策略或名词（如 CYQ / VWAP / Alpha / 融资 / RSRS / 背离）..."
            />
            {query ? (
              <button type="button" className="mk-chip" onClick={() => setQuery("")}>
                清空
              </button>
            ) : null}
          </div>
        </div>

        <div className="mk-alert-filters">
          {CATEGORIES.map((c) => (
            <button
              key={c.key}
              type="button"
              className={category === c.key ? "mk-chip mk-chip--on" : "mk-chip"}
              onClick={() => setCategory(c.key)}
            >
              {c.label}
            </button>
          ))}
        </div>
      </section>

      {/* Quick Visual Legend for Chart Badges */}
      {(category === "ALL" || category === "QUICKSTART" || category === "INTRADAY" || category === "DAILY_TECH") &&
      filteredBadges.length > 0 ? (
        <section className="mk-panel">
          <div className="mk-panel__head">
            <h3>图表标记徽章速查表（分时图 & 日线图）</h3>
            <span className="mk-muted mk-mono">共 {filteredBadges.length} 类标记</span>
          </div>
          <div className="mk-help-badges">
            {filteredBadges.map((b) => (
              <div key={b.tag} className="mk-help-badge-card">
                <span className="mk-help-dot" style={{ background: b.color }}>
                  {b.tag}
                </span>
                <div>
                  <div className="mk-help-badge-scope">{b.scope}</div>
                  <div className="mk-help-badge-desc">{b.desc}</div>
                </div>
              </div>
            ))}
          </div>
        </section>
      ) : null}

      {/* Detailed Glossary & Strategy Cards */}
      <section className="mk-panel">
        <div className="mk-panel__head">
          <h3>指标、名词与策略详解</h3>
          <span className="mk-muted mk-mono">命中 {filtered.length} / {GLOSSARY_ITEMS.length} 条</span>
        </div>

        {filtered.length === 0 ? (
          <div className="mk-strat-empty">未找到与 “{query}” 匹配的词条，请尝试更换关键词或切换到「全部百科」。</div>
        ) : (
          <div className="mk-help-grid">
            {filtered.map((item) => (
              <article key={item.id} className="mk-help-card">
                <div className="mk-help-card__head">
                  <div>
                    <h4>{item.title}</h4>
                    {item.alias ? <span className="mk-mono mk-muted mk-help-alias">{item.alias}</span> : null}
                  </div>
                  {item.badge ? (
                    <span className={`mk-pill mk-pill--${item.badgeTone ?? "info"}`}>{item.badge}</span>
                  ) : null}
                </div>

                {item.formula ? (
                  <div className="mk-help-formula mk-mono">
                    <strong>公式 / 口径：</strong>
                    {item.formula}
                  </div>
                ) : null}

                <div className="mk-help-sec">
                  <strong>核心含义</strong>
                  <p>{item.meaning}</p>
                </div>

                <div className="mk-help-sec">
                  <strong>实战怎么看</strong>
                  <p style={{ whiteSpace: "pre-line" }}>{item.howToRead}</p>
                </div>

                {item.pitfall ? (
                  <div className="mk-help-pitfall">
                    <strong>避坑与边界：</strong>
                    {item.pitfall}
                  </div>
                ) : null}
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
