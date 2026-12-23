import { useCallback, useEffect, useMemo, useState } from "react";
import { fetchCharacterGraph, fetchReadiness, fetchTitles, fetchTitleUnits } from "./api/client";
import { MobileBottomNav, MobileTopBar } from "./components/MobileNav";
import { Sidebar, type WorkspaceTab } from "./components/Sidebar";
import { StoryHero } from "./components/StoryHero";
import { CharacterGraphPanel } from "./features/graph/CharacterGraphPanel";
import { IngestModal } from "./features/ingest/IngestModal";
import { QaWorkspace } from "./features/qa/QaWorkspace";
import { SimilarTitlesPanel } from "./features/similar/SimilarTitlesPanel";
import { TriviaPanel } from "./features/trivia/TriviaPanel";
import { WatchClubPanel } from "./features/watch-club/WatchClubPanel";
import type { MediaTitle, MediaUnit, ReadinessStatus, StoryGraph } from "./types/api";

export default function App() {
  const [readiness, setReadiness] = useState<ReadinessStatus | null>(null);
  const [titles, setTitles] = useState<MediaTitle[]>([]);
  const [selectedSlug, setSelectedSlug] = useState<string>("");
  const [units, setUnits] = useState<MediaUnit[]>([]);
  const [selectedUnitOrder, setSelectedUnitOrder] = useState<number | null>(null);
  const [graph, setGraph] = useState<StoryGraph | null>(null);
  const [graphLoading, setGraphLoading] = useState(false);
  const [graphError, setGraphError] = useState<string | null>(null);
  const [graphRefreshToken, setGraphRefreshToken] = useState(0);
  const [selectedEntityId, setSelectedEntityId] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<WorkspaceTab>("qa");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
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

  useEffect(() => {
    if (!mobileDrawerOpen) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setMobileDrawerOpen(false);
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileDrawerOpen]);

  async function handleSelectTitle(slug: string) {
    if (slug === selectedSlug) return;
    setSelectedSlug(slug);
    setSelectedEntityId(null);
    setGraph(null);
    setGraphError(null);
    setGraphLoading(true);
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
  const activeTitleUnits = useMemo(
    () => (activeTitle ? units.filter((u) => u.title_id === activeTitle.id) : []),
    [activeTitle?.id, units]
  );
  const activeUnit =
    activeTitleUnits.find((u) => u.unit_order === selectedUnitOrder) ??
    activeTitleUnits[0] ??
    null;

  useEffect(() => {
    let cancelled = false;
    if (!activeTitle || !activeUnit) {
      setGraph(null);
      setGraphError(null);
      setGraphLoading(false);
      return;
    }

    setGraphLoading(true);
    setGraphError(null);
    fetchCharacterGraph(activeTitle.slug, activeUnit.unit_order, activeUnit.label)
      .then((data) => {
        if (cancelled) return;
        setGraph(data);
        setSelectedEntityId((prev) =>
          prev && data.entities.some((e) => e.id === prev)
            ? prev
            : data.entities.find((e) => e.entity_type === "character")?.id ??
              data.entities[0]?.id ??
              null
        );
      })
      .catch((err: Error) => {
        if (cancelled) return;
        setGraph(null);
        setGraphError(err.message);
      })
      .finally(() => {
        if (!cancelled) setGraphLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [activeTitle?.slug, activeUnit?.unit_order, activeUnit?.label, graphRefreshToken]);

  const introducedCharacters = useMemo(
    () => (graph?.entities ?? []).filter((e) => e.entity_type === "character"),
    [graph?.entities]
  );

  function handleInspectCharacter(entityId: string) {
    setSelectedEntityId(entityId);
    setActiveTab("graph");
  }

  return (
    <div className={`app-layout ${sidebarCollapsed ? "app-layout-collapsed" : ""}`}>
      <Sidebar
        titles={titles}
        selectedSlug={selectedSlug}
        activeTab={activeTab}
        readiness={readiness}
        collapsed={sidebarCollapsed}
        mobileOpen={mobileDrawerOpen}
        onCloseMobile={() => setMobileDrawerOpen(false)}
        onToggleCollapse={() => setSidebarCollapsed((prev) => !prev)}
        onSelectTab={(tab) => {
          setActiveTab(tab);
          setMobileDrawerOpen(false);
        }}
        onSelectTitle={(slug) => {
          void handleSelectTitle(slug);
          setMobileDrawerOpen(false);
        }}
        onOpenIngest={() => {
          setMobileDrawerOpen(false);
          setIngestOpen(true);
        }}
      />

      <div className="main-column">
        <MobileTopBar
          activeTitleName={activeTitle?.name}
          onOpenMenu={() => setMobileDrawerOpen(true)}
          onOpenIngest={() => setIngestOpen(true)}
        />
        <main className="workspace-body">
          {loadingError ? (
            <div className="panel" role="alert" style={{ borderColor: "var(--status-warn-border)" }}>
              <strong>Backend connection notice:</strong> {loadingError}
            </div>
          ) : null}

          <StoryHero
            title={activeTitle}
            units={activeTitleUnits}
            currentUnit={activeUnit}
            characters={introducedCharacters}
            charactersLoading={graphLoading}
            onSelectUnitOrder={setSelectedUnitOrder}
            onInspectCharacter={handleInspectCharacter}
          />

          <div key={activeTab} className="view-transition">
            {activeTab === "qa" ? <QaWorkspace title={activeTitle} currentUnit={activeUnit} /> : null}
            {activeTab === "graph" ? (
              <CharacterGraphPanel
                title={activeTitle}
                units={activeTitleUnits}
                currentUnit={activeUnit}
                graph={graph}
                loading={graphLoading}
                error={graphError}
                selectedEntityId={selectedEntityId}
                onSelectEntityId={setSelectedEntityId}
                onRefreshGraph={async () => {
                  setGraphRefreshToken((n) => n + 1);
                }}
              />
            ) : null}
            {activeTab === "watch" ? (
              <WatchClubPanel title={activeTitle} units={activeTitleUnits} currentUnit={activeUnit} />
            ) : null}
            {activeTab === "trivia" ? (
              <TriviaPanel title={activeTitle} units={activeTitleUnits} currentUnit={activeUnit} />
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

      <MobileBottomNav activeTab={activeTab} onSelectTab={setActiveTab} />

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
