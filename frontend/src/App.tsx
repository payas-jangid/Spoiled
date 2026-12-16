import { useCallback, useEffect, useState } from "react";
import { GitFork, MessageSquare, ShieldCheck, Sparkles } from "lucide-react";
import { fetchReadiness, fetchTitles, fetchTitleUnits } from "./api/client";
import { TitleProgressBar } from "./components/TitleProgressBar";
import { CharacterGraphPanel } from "./features/graph/CharacterGraphPanel";
import { IngestModal } from "./features/ingest/IngestModal";
import { QaWorkspace } from "./features/qa/QaWorkspace";
import { WatchClubPanel } from "./features/watch-club/WatchClubPanel";
import type { MediaTitle, MediaUnit, ReadinessStatus } from "./types/api";

type WorkspaceTab = "qa" | "graph" | "watch";

export default function App() {
  const [readiness, setReadiness] = useState<ReadinessStatus | null>(null);
  const [titles, setTitles] = useState<MediaTitle[]>([]);
  const [selectedSlug, setSelectedSlug] = useState<string>("");
  const [units, setUnits] = useState<MediaUnit[]>([]);
  const [selectedUnitOrder, setSelectedUnitOrder] = useState<number | null>(null);
  const [activeTab, setActiveTab] = useState<WorkspaceTab>("qa");
  const [ingestOpen, setIngestOpen] = useState(false);
  const [loadingError, setLoadingError] = useState<string | null>(null);

  const loadCatalog = useCallback(async (preferredSlug?: string, preferredUnitOrder?: number) => {
    setLoadingError(null);
    try {
      const [readyData, titleList] = await Promise.all([
        fetchReadiness().catch(() => null),
        fetchTitles(),
      ]);
      setReadiness(readyData);
      setTitles(titleList);

      const targetSlug =
        preferredSlug && titleList.some((t) => t.slug === preferredSlug)
          ? preferredSlug
          : titleList[0]?.slug ?? "";

      setSelectedSlug(targetSlug);
      if (targetSlug) {
        const unitList = await fetchTitleUnits(targetSlug);
        setUnits(unitList);
        if (preferredUnitOrder && unitList.some((u) => u.unit_order === preferredUnitOrder)) {
          setSelectedUnitOrder(preferredUnitOrder);
        } else {
          // Default to an early/mid unit so the spoiler gate is immediately visible.
          const defaultUnit = unitList.length > 2 ? unitList[Math.min(1, unitList.length - 1)] : unitList[0];
          setSelectedUnitOrder(defaultUnit?.unit_order ?? null);
        }
      } else {
        setUnits([]);
        setSelectedUnitOrder(null);
      }
    } catch (err) {
      setLoadingError((err as Error).message || "Unable to connect to Spoiled backend.");
    }
  }, []);

  useEffect(() => {
    void loadCatalog();
  }, [loadCatalog]);

  async function handleSelectTitle(slug: string) {
    if (slug === selectedSlug) return;
    setSelectedSlug(slug);
    setLoadingError(null);
    try {
      const unitList = await fetchTitleUnits(slug);
      setUnits(unitList);
      const defaultUnit = unitList.length > 2 ? unitList[1] : unitList[0];
      setSelectedUnitOrder(defaultUnit?.unit_order ?? null);
    } catch (err) {
      setLoadingError((err as Error).message);
    }
  }

  const activeTitle = titles.find((t) => t.slug === selectedSlug) ?? null;
  const activeUnit = units.find((u) => u.unit_order === selectedUnitOrder) ?? units[0] ?? null;

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-group">
          <div className="brand-mark" aria-hidden="true">
            <ShieldCheck size={22} />
          </div>
          <div>
            <h1 className="brand-title">Spoiled</h1>
            <p className="brand-subtitle">
              Progress-Gated Story Companion · Zero Future-Episode Leakage
            </p>
          </div>
        </div>

        <div className="topbar-controls">
          {readiness ? (
            <span className={`pill ${readiness.status === "ready" ? "pill-emerald" : "pill-rose"}`}>
              API {readiness.status === "ready" ? "Ready" : "Degraded"} (
              {readiness.checks.filter((c) => c.healthy).length}/{readiness.checks.length})
            </span>
          ) : (
            <span className="pill">Backend Offline</span>
          )}
          <a className="btn btn-ghost" href="/metrics" target="_blank" rel="noreferrer">
            Prometheus /metrics
          </a>
        </div>
      </header>

      {loadingError ? (
        <div className="panel" role="alert" style={{ borderColor: "rgba(244, 63, 94, 0.45)" }}>
          <strong>Backend connection notice:</strong> {loadingError}
        </div>
      ) : null}

      <TitleProgressBar
        titles={titles}
        selectedSlug={selectedSlug}
        units={units}
        currentUnit={activeUnit}
        onSelectTitle={(slug) => void handleSelectTitle(slug)}
        onSelectUnitOrder={setSelectedUnitOrder}
        onOpenIngest={() => setIngestOpen(true)}
      />

      <nav className="tabs-bar" aria-label="Workspace Views">
        <div className="tab-list" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "qa"}
            className={`tab-btn ${activeTab === "qa" ? "tab-btn-active" : ""}`}
            onClick={() => setActiveTab("qa")}
          >
            <Sparkles size={16} />
            Spoiler-Safe Q&amp;A
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "graph"}
            className={`tab-btn ${activeTab === "graph" ? "tab-btn-active" : ""}`}
            onClick={() => setActiveTab("graph")}
          >
            <GitFork size={16} />
            Character Graph
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "watch"}
            className={`tab-btn ${activeTab === "watch" ? "tab-btn-active" : ""}`}
            onClick={() => setActiveTab("watch")}
          >
            <MessageSquare size={16} />
            Watch-Club Rooms
          </button>
        </div>
      </nav>

      <main>
        {activeTab === "qa" ? <QaWorkspace title={activeTitle} currentUnit={activeUnit} /> : null}
        {activeTab === "graph" ? (
          <CharacterGraphPanel title={activeTitle} currentUnit={activeUnit} />
        ) : null}
        {activeTab === "watch" ? (
          <WatchClubPanel title={activeTitle} units={units} currentUnit={activeUnit} />
        ) : null}
      </main>

      <IngestModal
        key={`${selectedSlug}-${ingestOpen ? "open" : "closed"}`}
        open={ingestOpen}
        defaultSlug={selectedSlug}
        defaultName={activeTitle?.name ?? "The Clockwork Paradox"}
        defaultMediaType={activeTitle?.media_type ?? "tv_show"}
        onClose={() => setIngestOpen(false)}
        onIngested={async (slug, order) => {
          await loadCatalog(slug, order);
        }}
      />
    </div>
  );
}
