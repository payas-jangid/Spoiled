import { getMetricsUrl } from "../api/client";
import type { MediaTitle, ReadinessStatus } from "../types/api";
import {
  AskIcon,
  BookIcon,
  FilmIcon,
  GraphNodesIcon,
  PlusIcon,
  RoomsIcon,
  SidebarToggleIcon,
  SimilarIcon,
  SpoiledLogo,
  TriviaIcon,
} from "./Icons";

export type WorkspaceTab = "qa" | "graph" | "watch" | "trivia" | "similar";

interface SidebarProps {
  titles: MediaTitle[];
  selectedSlug: string;
  activeTab: WorkspaceTab;
  readiness: ReadinessStatus | null;
  collapsed: boolean;
  onToggleCollapse: () => void;
  onSelectTab: (tab: WorkspaceTab) => void;
  onSelectTitle: (slug: string) => void;
  onOpenIngest: () => void;
}

export function Sidebar({
  titles,
  selectedSlug,
  activeTab,
  readiness,
  collapsed,
  onToggleCollapse,
  onSelectTab,
  onSelectTitle,
  onOpenIngest,
}: SidebarProps) {
  const isReady = readiness?.status === "ready";
  const healthyCount = readiness?.checks.filter((c) => c.healthy).length ?? 0;
  const totalChecks = readiness?.checks.length ?? 0;

  return (
    <aside
      className={`sidebar ${collapsed ? "sidebar-collapsed" : ""}`}
      aria-label="Spoiled Sidebar"
    >
      <div className="sidebar-top-bar">
        {!collapsed ? (
          <div className="sidebar-brand">
            <div className="brand-mark">
              <SpoiledLogo size={16} />
            </div>
            <h1 className="brand-title">Spoiled</h1>
          </div>
        ) : null}

        <button
          type="button"
          className="icon-btn"
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          aria-expanded={!collapsed}
          title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          onClick={onToggleCollapse}
        >
          <SidebarToggleIcon collapsed={collapsed} size={16} />
        </button>
      </div>

      <nav className="sidebar-section" aria-label="Workspace Views">
        {!collapsed ? (
          <div className="sidebar-section-head">
            <span className="sidebar-heading">Views</span>
          </div>
        ) : null}
        <div
          role="tablist"
          aria-orientation="vertical"
          style={{ display: "flex", flexDirection: "column", gap: 4, width: "100%" }}
        >
          <button
            type="button"
            role="tab"
            aria-label="Ask Q&A"
            aria-selected={activeTab === "qa"}
            title="Ask Q&A"
            className={`nav-item ${activeTab === "qa" ? "nav-item-active" : ""}`}
            onClick={() => onSelectTab("qa")}
          >
            <AskIcon size={16} />
            {!collapsed ? <span>Ask Q&amp;A</span> : null}
          </button>
          <button
            type="button"
            role="tab"
            aria-label="Character Graph"
            aria-selected={activeTab === "graph"}
            title="Character Graph"
            className={`nav-item ${activeTab === "graph" ? "nav-item-active" : ""}`}
            onClick={() => onSelectTab("graph")}
          >
            <GraphNodesIcon size={16} />
            {!collapsed ? <span>Character Graph</span> : null}
          </button>
          <button
            type="button"
            role="tab"
            aria-label="Watch-Club Rooms"
            aria-selected={activeTab === "watch"}
            title="Watch-Club Rooms"
            className={`nav-item ${activeTab === "watch" ? "nav-item-active" : ""}`}
            onClick={() => onSelectTab("watch")}
          >
            <RoomsIcon size={16} />
            {!collapsed ? <span>Watch-Club</span> : null}
          </button>
          <button
            type="button"
            role="tab"
            aria-label="Trivia"
            aria-selected={activeTab === "trivia"}
            title="Trivia"
            className={`nav-item ${activeTab === "trivia" ? "nav-item-active" : ""}`}
            onClick={() => onSelectTab("trivia")}
          >
            <TriviaIcon size={16} />
            {!collapsed ? <span>Trivia</span> : null}
          </button>
          <button
            type="button"
            role="tab"
            aria-label="Similar Titles"
            aria-selected={activeTab === "similar"}
            title="Similar Titles"
            className={`nav-item ${activeTab === "similar" ? "nav-item-active" : ""}`}
            onClick={() => onSelectTab("similar")}
          >
            <SimilarIcon size={16} />
            {!collapsed ? <span>Similar</span> : null}
          </button>
        </div>
      </nav>

      <div className="sidebar-section">
        {!collapsed ? (
          <div className="sidebar-section-head">
            <span className="sidebar-heading">Library</span>
            <button
              type="button"
              className="icon-btn"
              onClick={onOpenIngest}
              title="Add Episode or Chapter"
              aria-label="Add Episode or Chapter"
            >
              <PlusIcon size={14} />
            </button>
          </div>
        ) : (
          <button
            type="button"
            className="nav-item"
            onClick={onOpenIngest}
            title="Add Episode or Chapter"
            aria-label="Add Episode or Chapter"
          >
            <PlusIcon size={15} />
          </button>
        )}

        <div style={{ display: "flex", flexDirection: "column", gap: 3, width: "100%" }}>
          {titles.map((title) => {
            const active = title.slug === selectedSlug;
            const initial = title.name.trim().charAt(0).toUpperCase() || "S";
            const isBook = title.media_type === "book" || title.media_type === "manga";

            return (
              <button
                key={title.id}
                type="button"
                title={title.name}
                aria-label={title.name}
                className={`story-item ${active ? "story-item-active" : ""}`}
                onClick={() => onSelectTitle(title.slug)}
              >
                {collapsed ? (
                  <span className="story-monogram">{initial}</span>
                ) : (
                  <>
                    <span style={{ color: "var(--text-muted)", display: "inline-flex" }}>
                      {isBook ? <BookIcon size={14} /> : <FilmIcon size={14} />}
                    </span>
                    <span className="story-label">{title.name}</span>
                  </>
                )}
              </button>
            );
          })}
        </div>
      </div>

      <div className="sidebar-footer">
        <span
          style={{ display: "inline-flex", alignItems: "center", gap: 7 }}
          title={readiness ? `API Ready (${healthyCount}/${totalChecks})` : "Backend Offline"}
        >
          <span className={`status-dot ${isReady ? "status-dot-ready" : "status-dot-warn"}`} />
          {!collapsed ? (readiness ? `Ready (${healthyCount}/${totalChecks})` : "Offline") : null}
        </span>
        {!collapsed ? (
          <a
            className="btn-ghost"
            style={{ padding: "2px 6px", fontSize: "0.74rem" }}
            href={getMetricsUrl()}
            target="_blank"
            rel="noreferrer"
          >
            Metrics
          </a>
        ) : null}
      </div>
    </aside>
  );
}
