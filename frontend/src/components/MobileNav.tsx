import {
  AskIcon,
  GraphNodesIcon,
  MenuIcon,
  PlusIcon,
  RoomsIcon,
  SimilarIcon,
  SpoiledLogo,
  TriviaIcon,
} from "./Icons";
import type { WorkspaceTab } from "./Sidebar";

interface MobileTopBarProps {
  activeTitleName?: string;
  onOpenMenu: () => void;
  onOpenIngest: () => void;
}

export function MobileTopBar({
  activeTitleName,
  onOpenMenu,
  onOpenIngest,
}: MobileTopBarProps) {
  return (
    <div className="mobile-top-bar" role="region" aria-label="Mobile navigation header">
      <button
        type="button"
        className="icon-btn mobile-icon-btn"
        aria-label="Open library menu"
        onClick={onOpenMenu}
      >
        <MenuIcon size={18} />
      </button>

      <div className="mobile-top-brand">
        <SpoiledLogo size={16} />
        <span className="mobile-top-title">{activeTitleName || "Spoiled"}</span>
      </div>

      <button
        type="button"
        className="icon-btn mobile-icon-btn"
        aria-label="Add Episode or Chapter"
        onClick={onOpenIngest}
      >
        <PlusIcon size={17} />
      </button>
    </div>
  );
}

interface MobileBottomNavProps {
  activeTab: WorkspaceTab;
  onSelectTab: (tab: WorkspaceTab) => void;
}

const MOBILE_TABS: Array<{ id: WorkspaceTab; label: string; ariaLabel: string }> = [
  { id: "qa", label: "Ask", ariaLabel: "Ask Q&A" },
  { id: "graph", label: "Graph", ariaLabel: "Character Graph" },
  { id: "watch", label: "Club", ariaLabel: "Watch-Club Rooms" },
  { id: "trivia", label: "Trivia", ariaLabel: "Trivia" },
  { id: "similar", label: "Similar", ariaLabel: "Similar Titles" },
];

export function MobileBottomNav({ activeTab, onSelectTab }: MobileBottomNavProps) {
  return (
    <nav className="mobile-bottom-nav" aria-label="Mobile workspace navigation">
      {MOBILE_TABS.map(({ id, label, ariaLabel }) => {
        const active = activeTab === id;
        return (
          <button
            key={id}
            type="button"
            className={`mobile-nav-btn ${active ? "mobile-nav-btn-active" : ""}`}
            aria-label={ariaLabel}
            aria-current={active ? "page" : undefined}
            onClick={() => onSelectTab(id)}
          >
            {id === "qa" ? <AskIcon size={17} /> : null}
            {id === "graph" ? <GraphNodesIcon size={17} /> : null}
            {id === "watch" ? <RoomsIcon size={17} /> : null}
            {id === "trivia" ? <TriviaIcon size={17} /> : null}
            {id === "similar" ? <SimilarIcon size={17} /> : null}
            <span>{label}</span>
          </button>
        );
      })}
    </nav>
  );
}
