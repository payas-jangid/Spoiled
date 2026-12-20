import { useState } from "react";
import { getMetricsUrl } from "../api/client";
import type { MediaTitle, MediaType, ReadinessStatus } from "../types/api";
import {
  AskIcon,
  CloseIcon,
  GraphNodesIcon,
  PlusIcon,
  RoomsIcon,
  SidebarToggleIcon,
  SimilarIcon,
  SpoiledLogo,
  TriviaIcon,
} from "./Icons";
import { PosterThumb } from "./PosterThumb";

export type WorkspaceTab = "qa" | "graph" | "watch" | "trivia" | "similar";

const MEDIA_LABELS: Record<MediaType, string> = {
  tv_show: "TV Show",
  anime: "Anime",
  movie: "Movie",
  book: "Book",
  manga: "Manga",
};

interface SidebarProps {
  titles: MediaTitle[];
  selectedSlug: string;
  activeTab: WorkspaceTab;
  readiness: ReadinessStatus | null;
  collapsed: boolean;
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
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
  mobileOpen = false,
  onCloseMobile,
  onToggleCollapse,
  onSelectTab,
  onSelectTitle,
  onOpenIngest,
}: SidebarProps) {
  const [failedPosters, setFailedPosters] = useState<Record<string, boolean>>({});
  const isCompact = collapsed && !mobileOpen;
  const isReady = readiness?.status === "ready";
  const healthyCount = readiness?.checks.filter((c) => c.healthy).length ?? 0;
  const totalChecks = readiness?.checks.length ?? 0;

  return (
    <>
      {mobileOpen ? (
        <div
          className="sidebar-backdrop"
          aria-hidden="true"
          onClick={onCloseMobile}
        />
      ) : null}
      <aside
        className={`sidebar ${collapsed ? "sidebar-collapsed" : ""} ${
          mobileOpen ? "sidebar-mobile-open" : ""
        }`.trim()}
        aria-label="Spoiled Sidebar"
      >
        <div className="sidebar-top-bar">
          {!isCompact ? (
            <div className="sidebar-brand">
              <div className="brand-mark">
                <SpoiledLogo size={16} />
              </div>
              <h1 className="brand-title">Spoiled</h1>
            </div>
          ) : null}

          <button
            type="button"
            className="icon-btn sidebar-collapse-btn"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-expanded={!collapsed}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            onClick={onToggleCollapse}
          >
            <SidebarToggleIcon collapsed={collapsed} size={16} />
          </button>

          <button
            type="button"
            className="icon-btn sidebar-mobile-close"
            aria-label="Close library menu"
            onClick={onCloseMobile}
          >
            <CloseIcon size={17} />
          </button>
        </div>

      <nav className="sidebar-section" aria-label="Workspace Views">
        {!isCompact ? (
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
            {!isCompact ? <span>Ask Q&amp;A</span> : null}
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
            {!isCompact ? <span>Character Graph</span> : null}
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
            {!isCompact ? <span>Watch-Club</span> : null}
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
            {!isCompact ? <span>Trivia</span> : null}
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
            {!isCompact ? <span>Similar</span> : null}
          </button>
        </div>
      </nav>

      <div className="sidebar-section">
        {!isCompact ? (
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

        <div style={{ display: "flex", flexDirection: "column", gap: 7, width: "100%" }}>
          {titles.map((title) => {
            const active = title.slug === selectedSlug;
            const hasBannerPoster = Boolean(title.poster_url) && !failedPosters[title.poster_url!];

            if (isCompact) {
              return (
                <button
                  key={title.id}
                  type="button"
                  title={title.name}
                  aria-label={title.name}
                  className={`story-item ${active ? "story-item-active" : ""}`}
                  onClick={() => {
                    onSelectTitle(title.slug);
                    onCloseMobile?.();
                  }}
                >
                  <PosterThumb
                    posterUrl={title.poster_url}
                    title={title.name}
                    mediaType={title.media_type}
                    size="sm"
                  />
                </button>
              );
            }

            return (
              <button
                key={title.id}
                type="button"
                title={title.name}
                aria-label={title.name}
                className={`story-banner ${active ? "story-banner-active" : ""}`}
                onClick={() => {
                  onSelectTitle(title.slug);
                  onCloseMobile?.();
                }}
              >
                {hasBannerPoster ? (
                  <img
                    src={title.poster_url!}
                    alt={`${title.name} poster`}
                    className="story-banner-bg"
                    loading="lazy"
                    onError={() =>
                      setFailedPosters((prev) => ({
                        ...prev,
                        [title.poster_url!]: true,
                      }))
                    }
                  />
                ) : (
                  <span className="story-banner-fallback" aria-hidden="true">
                    {title.name.trim().charAt(0).toUpperCase() || "S"}
                  </span>
                )}
                <span className="story-banner-scrim" aria-hidden="true" />
                <span className="story-banner-content">
                  <span className="story-banner-title">{title.name}</span>
                  <span className="story-banner-type">{MEDIA_LABELS[title.media_type]}</span>
                </span>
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
          {!isCompact ? (readiness ? `Ready (${healthyCount}/${totalChecks})` : "Offline") : null}
        </span>
        {!isCompact ? (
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
    </>
  );
}
