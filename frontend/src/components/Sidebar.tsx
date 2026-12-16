import { BookOpen, GitFork, MessageSquare, Plus, ShieldCheck, Sparkles, Tv } from "lucide-react";
import type { MediaTitle, ReadinessStatus } from "../types/api";

export type WorkspaceTab = "qa" | "graph" | "watch";

interface SidebarProps {
  titles: MediaTitle[];
  selectedSlug: string;
  activeTab: WorkspaceTab;
  readiness: ReadinessStatus | null;
  onSelectTab: (tab: WorkspaceTab) => void;
  onSelectTitle: (slug: string) => void;
  onOpenIngest: () => void;
}

function mediaIcon(mediaType: MediaTitle["media_type"]) {
  if (mediaType === "book" || mediaType === "manga") {
    return <BookOpen size={13} />;
  }
  return <Tv size={13} />;
}

export function Sidebar({
  titles,
  selectedSlug,
  activeTab,
  readiness,
  onSelectTab,
  onSelectTitle,
  onOpenIngest,
}: SidebarProps) {
  const isReady = readiness?.status === "ready";
  const healthyCount = readiness?.checks.filter((c) => c.healthy).length ?? 0;
  const totalChecks = readiness?.checks.length ?? 0;

  return (
    <aside className="sidebar" aria-label="Spoiled Navigation Sidebar">
      <div className="sidebar-brand">
        <div className="brand-mark" aria-hidden="true">
          <ShieldCheck size={18} />
        </div>
        <div>
          <h1 className="brand-title">Spoiled</h1>
          <p className="brand-subtitle">Zero-spoiler companion</p>
        </div>
      </div>

      <nav className="sidebar-section" aria-label="Workspace Views">
        <div className="sidebar-section-head">
          <span className="sidebar-heading">Workspace</span>
        </div>
        <div role="tablist" aria-orientation="vertical" style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "qa"}
            className={`nav-item ${activeTab === "qa" ? "nav-item-active" : ""}`}
            onClick={() => onSelectTab("qa")}
          >
            <Sparkles size={16} />
            Spoiler-Safe Q&amp;A
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "graph"}
            className={`nav-item ${activeTab === "graph" ? "nav-item-active" : ""}`}
            onClick={() => onSelectTab("graph")}
          >
            <GitFork size={16} />
            Character Graph
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "watch"}
            className={`nav-item ${activeTab === "watch" ? "nav-item-active" : ""}`}
            onClick={() => onSelectTab("watch")}
          >
            <MessageSquare size={16} />
            Watch-Club Rooms
          </button>
        </div>
      </nav>

      <div className="sidebar-section">
        <div className="sidebar-section-head">
          <span className="sidebar-heading">Your Stories</span>
          <button
            type="button"
            className="btn btn-compact"
            onClick={onOpenIngest}
            title="Ingest Episode / Chapter"
          >
            <Plus size={13} />
            Add
          </button>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          {titles.map((title) => {
            const active = title.slug === selectedSlug;
            return (
              <button
                key={title.id}
                type="button"
                className={`story-item ${active ? "story-item-active" : ""}`}
                onClick={() => onSelectTitle(title.slug)}
              >
                <div className="story-item-top">
                  <span>{title.name}</span>
                </div>
                <span className="story-item-meta">
                  {mediaIcon(title.media_type)}
                  {title.media_type.replace("_", " ")}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="sidebar-footer">
        <span style={{ display: "inline-flex", alignItems: "center", gap: 7 }}>
          <span className={`status-dot ${isReady ? "status-dot-ready" : "status-dot-warn"}`} />
          {readiness ? `API Ready (${healthyCount}/${totalChecks})` : "Backend Offline"}
        </span>
        <a className="btn-ghost" style={{ padding: "3px 6px", fontSize: "0.75rem" }} href="/metrics" target="_blank" rel="noreferrer">
          /metrics
        </a>
      </div>
    </aside>
  );
}
