import { CircleDot } from "lucide-react";
import type { CommandModule } from "../workbench";

type CommandRailProps = {
  activeKey: string;
  modules: CommandModule[];
  rowCounts: Record<string, number>;
  onSelect: (key: string) => void;
};

export function CommandRail({ activeKey, modules, rowCounts, onSelect }: CommandRailProps) {
  return (
    <aside className="command-rail" aria-label="指挥模块">
      <div className="command-rail__mark">
        <CircleDot size={18} aria-hidden="true" />
        <span>复盘指挥台</span>
      </div>
      <nav>
        {modules.map((module) => (
          <button
            type="button"
            key={module.key}
            className={activeKey === module.key ? "command-rail__item command-rail__item--active" : "command-rail__item"}
            onClick={() => onSelect(module.key)}
          >
            <span>{module.label}</span>
            <strong>{rowCounts[module.key] ?? 0}</strong>
          </button>
        ))}
      </nav>
    </aside>
  );
}
