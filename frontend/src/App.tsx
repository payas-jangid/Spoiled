import { useCallback, useEffect, useState } from "react";
import { fetchReadiness, fetchTitles, fetchTitleUnits } from "./api/client";
import { ProgressHeader } from "./components/ProgressHeader";
import { Sidebar, type WorkspaceTab } from "./components/Sidebar";
import { CharacterGraphPanel } from "./features/graph/CharacterGraphPanel";
import { IngestModal } from "./features/ingest/IngestModal";
import { QaWorkspace } from "./features/qa/QaWorkspace";
import { SimilarTitlesPanel } from "./features/similar/SimilarTitlesPanel";
import { TriviaPanel } from "./features/trivia/TriviaPanel";
import { WatchClubPanel } from "./features/watch-club/WatchClubPanel";
import type { MediaTitle, MediaUnit, ReadinessStatus } from "./types/api";

export default function App() {
  const [readiness, setReadiness] = useState<ReadinessStatus | null>(null);
  const [titles, setTitles] = useState<MediaTitle[]>([]);
  const [selectedSlug, setSelectedSlug] = useState<string>("");
  const [units, setUnits] = useState<MediaUnit[]>([]);
  const [selectedUnitOrder, setSelectedUnitOrder] = useState<number | null>(null);
  const [activeTab, setActiveTab] = useState<WorkspaceTab>("qa");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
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
          const defaultUnit =
            unitList.length > 2 ? unitList[Math.min(1, unitList.length - 1)] : unitList[0];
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
    <div className={`app-layout ${sidebarCollapsed ? "app-layout-collapsed" : ""}`}>
      <Sidebar
        titles={titles}
        selectedSlug={selectedSlug}
        activeTab={activeTab}
        readiness={readiness}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
        onSelectTab={setActiveTab}
        onSelectTitle={(slug) => void handleSelectTitle(slug)}
        onOpenIngest={() => setIngestOpen(true)}
      />

      <div className="main-column">
        <ProgressHeader
          title={activeTitle}
          units={units}
          currentUnit={activeUnit}
          onSelectUnitOrder={setSelectedUnitOrder}
        />

        <main className="workspace-body">
          {loadingError ? (
            <div className="panel" role="alert" style={{ borderColor: "var(--status-warn-border)" }}>
              <strong>Backend connection notice:</strong> {loadingError}
            </div>
          ) : null}

          <div key={activeTab} className="view-transition">
            {activeTab === "qa" ? <QaWorkspace title={activeTitle} currentUnit={activeUnit} /> : null}
            {activeTab === "graph" ? (
              <CharacterGraphPanel title={activeTitle} currentUnit={activeUnit} />
            ) : null}
            {activeTab === "watch" ? (
              <WatchClubPanel title={activeTitle} units={units} currentUnit={activeUnit} />
            ) : null}
            {activeTab === "trivia" ? (
              <TriviaPanel title={activeTitle} units={units} currentUnit={activeUnit} />
            ) : null}
            {activeTab === "similar" ? (
              <SimilarTitlesPanel
                title={activeTitle}
                onSelectTitle={(slug) => void handleSelectTitle(slug)}
                onImportedTitle={async (slug, order) => {
                  await loadCatalog(slug, order);
                }}
              />
            ) : null}
          </div>
        </main>
      </div>

      <IngestModal
        key={`${selectedSlug}-${ingestOpen ? "open" : "closed"}`}
        open={ingestOpen}
        defaultSlug={selectedSlug}
        defaultName={activeTitle?.name ?? "The Clockwork Paradox"}
        defaultMediaType={activeTitle?.media_type ?? "tv_show"}
        defaultPosterUrl={activeTitle?.poster_url}
        onClose={() => setIngestOpen(false)}
        onIngested={async (slug, order) => {
          await loadCatalog(slug, order);
        }}
      />
    </div>
  );
}
