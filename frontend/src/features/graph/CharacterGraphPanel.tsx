import { useEffect, useMemo, useState } from "react";
import {
  addGraphRelation,
  enrichGraphFromPlot,
  extractGraphFromNotes,
  fetchCharacterGraph,
} from "../../api/client";
import { CharacterAvatar } from "../../components/CharacterAvatar";
import { CollapseIcon, ExpandIcon } from "../../components/Icons";
import type { EntityNode, MediaTitle, MediaUnit, RelationEdge, StoryGraph } from "../../types/api";

interface CharacterGraphPanelProps {
  title: MediaTitle | null;
  units?: MediaUnit[];
  currentUnit: MediaUnit | null;
  graph?: StoryGraph | null;
  loading?: boolean;
  error?: string | null;
  selectedEntityId?: string | null;
  onSelectEntityId?: (entityId: string | null) => void;
  onRefreshGraph?: () => Promise<void>;
}

interface PositionedNode {
  entity: EntityNode;
  x: number;
  y: number;
}

function nodeStroke(entityType: string): string {
  if (entityType === "character") return "#d4d4d8";
  if (entityType === "artifact") return "#71717a";
  return "#52525b";
}

function layoutNodes(
  entities: EntityNode[],
  width = 840,
  height = 520
): PositionedNode[] {
  const count = entities.length;
  if (count === 0) return [];
  if (count === 1) {
    return [{ entity: entities[0], x: width / 2, y: height / 2 }];
  }

  const cx = width / 2;
  const cy = height / 2;

  // Dual-ring layout for dense graphs: characters on outer ring, places/artifacts inside.
  if (count >= 12) {
    const charEntities = entities.filter((e) => e.entity_type === "character");
    const otherEntities = entities.filter((e) => e.entity_type !== "character");

    if (charEntities.length > 0 && otherEntities.length > 0) {
      const outerRx = width * 0.42;
      const outerRy = height * 0.4;
      const innerRx = width * 0.21;
      const innerRy = height * 0.2;

      const positionedChars = charEntities.map((entity, index) => {
        const angle = (2 * Math.PI * index) / charEntities.length - Math.PI / 2;
        return {
          entity,
          x: cx + outerRx * Math.cos(angle),
          y: cy + outerRy * Math.sin(angle),
        };
      });
      const positionedOthers = otherEntities.map((entity, index) => {
        const angle =
          (2 * Math.PI * index) / otherEntities.length -
          Math.PI / 2 +
          Math.PI / otherEntities.length;
        return {
          entity,
          x: cx + innerRx * Math.cos(angle),
          y: cy + innerRy * Math.sin(angle),
        };
      });
      return [...positionedChars, ...positionedOthers];
    }
  }

  const rx = Math.min(width * 0.39, count >= 14 ? width * 0.42 : 315);
  const ry = Math.min(height * 0.38, count >= 14 ? height * 0.4 : 190);

  return entities.map((entity, index) => {
    const angle = (2 * Math.PI * index) / count - Math.PI / 2;
    return {
      entity,
      x: cx + rx * Math.cos(angle),
      y: cy + ry * Math.sin(angle),
    };
  });
}

export function CharacterGraphPanel({
  title,
  units = [],
  currentUnit,
  graph: controlledGraph,
  loading: controlledLoading,
  error: controlledError,
  selectedEntityId: controlledSelectedId,
  onSelectEntityId,
  onRefreshGraph,
}: CharacterGraphPanelProps) {
  const isControlled = controlledGraph !== undefined;
  const [localGraph, setLocalGraph] = useState<StoryGraph | null>(null);
  const [localLoading, setLocalLoading] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const [localSelectedEntityId, setLocalSelectedEntityId] = useState<string | null>(null);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);
  const [toolPanel, setToolPanel] = useState<"none" | "link" | "extract">("none");
  const [sourceName, setSourceName] = useState("");
  const [targetName, setTargetName] = useState("");
  const [relationType, setRelationType] = useState("");
  const [relationSummary, setRelationSummary] = useState("");
  const [relationUnitOrder, setRelationUnitOrder] = useState<number>(currentUnit?.unit_order ?? 1);
  const [extractNotes, setExtractNotes] = useState("");
  const [actionBusy, setActionBusy] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<{ kind: "ok" | "warn"; text: string } | null>(
    null
  );
  const [expanded, setExpanded] = useState(false);
  const [hoveredEdgeId, setHoveredEdgeId] = useState<string | null>(null);
  const [showAllLabels, setShowAllLabels] = useState(false);

  useEffect(() => {
    if (!expanded) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setExpanded(false);
    }
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [expanded]);

  useEffect(() => {
    if (currentUnit) {
      setRelationUnitOrder(currentUnit.unit_order);
    }
  }, [currentUnit?.unit_order]);

  useEffect(() => {
    setActionNotice(null);
    setToolPanel("none");
  }, [title?.slug]);

  async function refreshCurrentGraph() {
    if (onRefreshGraph) {
      await onRefreshGraph();
    } else if (title && currentUnit) {
      const data = await fetchCharacterGraph(title.slug, currentUnit.unit_order, currentUnit.label);
      setLocalGraph(data);
    }
  }

  async function handleAutoBuildFromPlot(customText?: string) {
    if (!title) return;
    setActionBusy("enrich");
    setActionNotice(null);
    try {
      const res = await enrichGraphFromPlot(title.slug, customText);
      const isOk = res.status === "enriched" || res.status === "plot_indexed_needs_llm";
      setActionNotice({ kind: isOk ? "ok" : "warn", text: res.message });
      if (res.units_indexed > 0 || res.relations_upserted > 0) {
        await refreshCurrentGraph();
      }
    } catch (err) {
      setActionNotice({ kind: "warn", text: (err as Error).message });
    } finally {
      setActionBusy(null);
    }
  }

  async function handleSaveLink(e: React.FormEvent) {
    e.preventDefault();
    if (!title || !sourceName.trim() || !targetName.trim() || !relationType.trim() || !relationSummary.trim()) {
      return;
    }
    const targetUnit = units.find((u) => u.unit_order === relationUnitOrder) ?? currentUnit;
    setActionBusy("link");
    setActionNotice(null);
    try {
      await addGraphRelation(title.slug, {
        source_name: sourceName.trim(),
        target_name: targetName.trim(),
        relation_type: relationType.trim(),
        summary: relationSummary.trim(),
        revealed_at_unit_order: targetUnit?.unit_order ?? relationUnitOrder,
        revealed_unit_label: targetUnit?.label,
      });
      setRelationType("");
      setRelationSummary("");
      setActionNotice({
        kind: "ok",
        text: `Added link ${sourceName.trim()} → ${targetName.trim()} (${targetUnit?.label ?? relationUnitOrder}).`,
      });
      setToolPanel("none");
      await refreshCurrentGraph();
    } catch (err) {
      setActionNotice({ kind: "warn", text: (err as Error).message });
    } finally {
      setActionBusy(null);
    }
  }

  async function handleExtractNotes(e: React.FormEvent) {
    e.preventDefault();
    if (!title || !currentUnit || !extractNotes.trim()) return;
    setActionBusy("extract");
    setActionNotice(null);
    try {
      const res = await extractGraphFromNotes(
        title.slug,
        currentUnit.unit_order,
        currentUnit.label,
        extractNotes.trim()
      );
      setExtractNotes("");
      setActionNotice({
        kind: "ok",
        text: `Extracted ${res.entities_upserted} entities and ${res.relations_upserted} links at ${res.unit_label}.`,
      });
      setToolPanel("none");
      await refreshCurrentGraph();
    } catch (err) {
      setActionNotice({ kind: "warn", text: (err as Error).message });
    } finally {
      setActionBusy(null);
    }
  }

  const graph = isControlled ? controlledGraph : localGraph;
  const loading = isControlled ? Boolean(controlledLoading) : localLoading;
  const error = isControlled ? (controlledError ?? null) : localError;
  const selectedEntityId =
    controlledSelectedId !== undefined ? controlledSelectedId : localSelectedEntityId;

  function selectEntity(entityId: string | null) {
    if (onSelectEntityId) {
      onSelectEntityId(entityId);
    } else {
      setLocalSelectedEntityId(entityId);
    }
    setSelectedEdgeId(null);
  }

  useEffect(() => {
    if (isControlled) return;
    let cancelled = false;
    if (!title || !currentUnit) {
      setLocalGraph(null);
      return;
    }

    setLocalLoading(true);
    setLocalError(null);
    fetchCharacterGraph(title.slug, currentUnit.unit_order, currentUnit.label)
      .then((data) => {
        if (cancelled) return;
        setLocalGraph(data);
        setSelectedEdgeId(null);
        setLocalSelectedEntityId((prev) =>
          prev && data.entities.some((e) => e.id === prev)
            ? prev
            : data.entities.find((e) => e.entity_type === "character")?.id ??
              data.entities[0]?.id ??
              null
        );
      })
      .catch((err: Error) => {
        if (cancelled) return;
        setLocalError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLocalLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [isControlled, title?.slug, currentUnit?.unit_order, currentUnit?.label]);

  useEffect(() => {
    setSelectedEdgeId(null);
  }, [title?.slug, currentUnit?.unit_order]);

  const entityCount = graph?.entities.length ?? 0;
  const isDense = (graph?.relations.length ?? 0) > 10;
  const canvasWidth = expanded ? (entityCount >= 18 ? 1360 : 1180) : entityCount >= 18 ? 980 : 840;
  const canvasHeight = expanded ? (entityCount >= 18 ? 820 : 700) : entityCount >= 18 ? 620 : 520;

  const positioned = useMemo(
    () => layoutNodes(graph?.entities ?? [], canvasWidth, canvasHeight),
    [graph?.entities, canvasWidth, canvasHeight]
  );
  const posById = useMemo(
    () => new Map(positioned.map((item) => [item.entity.id, item])),
    [positioned]
  );
  const entityById = useMemo(
    () => new Map((graph?.entities ?? []).map((e) => [e.id, e])),
    [graph?.entities]
  );
  const characters = useMemo(
    () => (graph?.entities ?? []).filter((e) => e.entity_type === "character"),
    [graph?.entities]
  );

  const selectedEntity =
    (selectedEntityId ? entityById.get(selectedEntityId) : null) ??
    characters[0] ??
    graph?.entities[0] ??
    null;
  const effectiveSelectedId = selectedEntity?.id ?? null;
  const selectedEdge: RelationEdge | null =
    selectedEdgeId && graph ? graph.relations.find((r) => r.id === selectedEdgeId) ?? null : null;

  const connectedRelations = useMemo(() => {
    if (!graph || !selectedEntity) return [];
    return graph.relations.filter(
      (r) => r.source_entity_id === selectedEntity.id || r.target_entity_id === selectedEntity.id
    );
  }, [graph, selectedEntity]);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      {expanded ? (
        <div
          className="graph-expand-backdrop"
          aria-hidden="true"
          onClick={() => setExpanded(false)}
        />
      ) : null}
      <div className={`graph-layout ${expanded ? "graph-layout-expanded" : ""}`.trim()}>
        <div className="panel graph-main-panel" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <div className="panel-header" style={{ marginBottom: 0 }}>
            <div>
              <h2 className="panel-title">Character Graph</h2>
              <p className="muted-note">
                {graph?.entities.length ?? 0} entities · {graph?.relations.length ?? 0} links up to{" "}
                <strong>{currentUnit?.label ?? "—"}</strong>
                {graph?.llm_enabled ? ` · AI (${graph.llm_provider})` : ""}
              </p>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
              {isDense ? (
                <button
                  type="button"
                  className={`btn btn-compact ${showAllLabels ? "chip-selected" : ""}`}
                  onClick={() => setShowAllLabels((prev) => !prev)}
                >
                  {showAllLabels ? "Focus Labels" : "All Labels"}
                </button>
              ) : null}
              <button
                type="button"
                className="btn btn-compact"
                disabled={!title || !currentUnit || actionBusy !== null}
                onClick={() => void handleAutoBuildFromPlot()}
              >
                {actionBusy === "enrich" ? "Building..." : "Auto-Build from Plot"}
              </button>
              <button
                type="button"
                className={`btn btn-compact ${toolPanel === "link" ? "chip-selected" : ""}`}
                disabled={!title || !currentUnit}
                onClick={() => setToolPanel((p) => (p === "link" ? "none" : "link"))}
              >
                + Add Link
              </button>
              <button
                type="button"
                className={`btn btn-compact ${toolPanel === "extract" ? "chip-selected" : ""}`}
                disabled={!title || !currentUnit}
                onClick={() => setToolPanel((p) => (p === "extract" ? "none" : "extract"))}
              >
                Extract Notes
              </button>
              <button
                type="button"
                className={`btn btn-compact ${expanded ? "chip-selected" : ""}`}
                aria-expanded={expanded}
                aria-label={expanded ? "Collapse character graph" : "Expand character graph"}
                title={expanded ? "Collapse graph (Esc)" : "Expand graph"}
                onClick={() => setExpanded((prev) => !prev)}
              >
                {expanded ? <CollapseIcon size={13} /> : <ExpandIcon size={13} />}
                <span>{expanded ? "Collapse" : "Expand"}</span>
              </button>
            </div>
          </div>

          {error ? <p className="pill pill-warn">{error}</p> : null}
          {actionNotice ? (
            <p
              className={`citation-card ${actionNotice.kind === "warn" ? "answer-card-abstained" : ""}`}
              style={{ margin: 0, padding: "10px 12px", cursor: "default" }}
            >
              {actionNotice.text}
            </p>
          ) : null}

          {!loading &&
          graph &&
          graph.entities.length > 0 &&
          graph.relations.length === 0 &&
          !actionNotice ? (
            <div
              className="citation-card"
              style={{ margin: 0, padding: "10px 12px", cursor: "default" }}
            >
              <p className="muted-note" style={{ margin: 0, color: "var(--text-secondary)" }}>
                Cast imported from TMDB — no relationship links mapped yet. Click{" "}
                <strong>Auto-Build from Plot</strong> to pull timeline &amp; links automatically, or
                use <strong>+ Add Link</strong> / <strong>Extract Notes</strong>.
              </p>
            </div>
          ) : null}

          {toolPanel === "link" ? (
            <form
              className="citation-card"
              style={{ display: "flex", flexDirection: "column", gap: 10, cursor: "default" }}
              onSubmit={(e) => void handleSaveLink(e)}
            >
              <datalist id="spoiled-cast-names">
                {(graph?.entities ?? []).map((ent) => (
                  <option key={ent.id} value={ent.canonical_name} />
                ))}
              </datalist>
              <div className="form-grid">
                <label className="field-label">
                  From
                  <input
                    list="spoiled-cast-names"
                    className="input-field"
                    placeholder="e.g. Fletcher"
                    value={sourceName}
                    onChange={(e) => setSourceName(e.target.value)}
                    required
                  />
                </label>
                <label className="field-label">
                  To
                  <input
                    list="spoiled-cast-names"
                    className="input-field"
                    placeholder="e.g. Andrew"
                    value={targetName}
                    onChange={(e) => setTargetName(e.target.value)}
                    required
                  />
                </label>
                <label className="field-label">
                  Relationship
                  <input
                    className="input-field"
                    placeholder="e.g. mentors, dates, rivals_with"
                    value={relationType}
                    onChange={(e) => setRelationType(e.target.value)}
                    required
                  />
                </label>
                <label className="field-label">
                  Revealed at
                  <select
                    className="input-field"
                    value={relationUnitOrder}
                    onChange={(e) => setRelationUnitOrder(Number(e.target.value))}
                  >
                    {(units.length > 0 ? units : currentUnit ? [currentUnit] : []).map((u) => (
                      <option key={u.id} value={u.unit_order}>
                        {u.label}
                        {u.name ? ` · ${u.name}` : ""}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <label className="field-label">
                Summary
                <input
                  className="input-field"
                  placeholder="Short spoiler-safe explanation of this link..."
                  value={relationSummary}
                  onChange={(e) => setRelationSummary(e.target.value)}
                  required
                />
              </label>
              <div className="panel-header" style={{ marginBottom: 0 }}>
                <span className="muted-note">
                  Existing cast portraits are preserved automatically.
                </span>
                <button type="submit" className="btn btn-primary btn-compact" disabled={actionBusy !== null}>
                  {actionBusy === "link" ? "Saving..." : "Save Link"}
                </button>
              </div>
            </form>
          ) : null}

          {toolPanel === "extract" ? (
            <form
              className="citation-card"
              style={{ display: "flex", flexDirection: "column", gap: 10, cursor: "default" }}
              onSubmit={(e) => void handleExtractNotes(e)}
            >
              <label className="field-label">
                Paste Plot or Scene Notes
                <textarea
                  className="input-field"
                  rows={4}
                  placeholder={`Paste notes for ${currentUnit?.label ?? "this checkpoint"} or a full plot summary (blank line between paragraphs)...`}
                  value={extractNotes}
                  onChange={(e) => setExtractNotes(e.target.value)}
                  required
                />
              </label>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", justifyContent: "flex-end" }}>
                <button
                  type="button"
                  className="btn btn-compact"
                  disabled={actionBusy !== null || !extractNotes.trim()}
                  onClick={() => void handleAutoBuildFromPlot(extractNotes.trim())}
                >
                  {actionBusy === "enrich" ? "Distributing..." : "Spread Across Full Timeline"}
                </button>
                <button
                  type="submit"
                  className="btn btn-primary btn-compact"
                  disabled={actionBusy !== null || !currentUnit || !extractNotes.trim()}
                >
                  {actionBusy === "extract" ? "Extracting..." : `Extract at ${currentUnit?.label ?? ""}`}
                </button>
              </div>
            </form>
          ) : null}

          <div className={`graph-canvas-wrap ${expanded ? "graph-canvas-wrap-expanded" : ""}`.trim()}>
            {positioned.length === 0 ? (
              <div style={{ height: 460, display: "grid", placeItems: "center", padding: 24 }}>
                <p className="muted-note">
                  {loading
                    ? "Loading character graph..."
                    : "No entities revealed up to this checkpoint yet."}
                </p>
              </div>
            ) : (
              <svg
                className={`graph-svg ${expanded ? "graph-svg-expanded" : ""}`.trim()}
                viewBox={`0 0 ${canvasWidth} ${canvasHeight}`}
                role="img"
                aria-label="Character relationship graph"
              >
                <defs>
                  <marker
                    id="arrow-default"
                    viewBox="0 0 10 10"
                    refX="9"
                    refY="5"
                    markerWidth="6"
                    markerHeight="6"
                    orient="auto-start-reverse"
                  >
                    <path d="M 0 1 L 10 5 L 0 9 z" fill="rgba(255, 255, 255, 0.3)" />
                  </marker>
                  <marker
                    id="arrow-active"
                    viewBox="0 0 10 10"
                    refX="9"
                    refY="5"
                    markerWidth="7"
                    markerHeight="7"
                    orient="auto-start-reverse"
                  >
                    <path d="M 0 1 L 10 5 L 0 9 z" fill="#fafafa" />
                  </marker>
                  {positioned.map(({ entity }) =>
                    entity.image_url ? (
                      <clipPath key={`clip-${entity.id}`} id={`node-clip-${entity.id}`}>
                        <circle r={effectiveSelectedId === entity.id ? 26 : 22} />
                      </clipPath>
                    ) : null
                  )}
                </defs>

                {graph?.relations.map((edge, idx) => {
                  const src = posById.get(edge.source_entity_id);
                  const tgt = posById.get(edge.target_entity_id);
                  if (!src || !tgt) return null;

                  const dx = tgt.x - src.x;
                  const dy = tgt.y - src.y;
                  const dist = Math.hypot(dx, dy) || 1;
                  const offset = 34;
                  const x1 = src.x + (dx / dist) * offset;
                  const y1 = src.y + (dy / dist) * offset;
                  const x2 = tgt.x - (dx / dist) * (offset + 6);
                  const y2 = tgt.y - (dy / dist) * (offset + 6);
                  // Gently pull edge pills toward the interior center so they clear outer node sublabels.
                  const rawMx = (x1 + x2) / 2;
                  const rawMy = (y1 + y2) / 2;
                  const pull = 0.2;
                  const mx = rawMx + (canvasWidth / 2 - rawMx) * pull;
                  const my = rawMy + (canvasHeight / 2 - rawMy) * pull + (idx % 2 === 0 ? -12 : 12);

                  const isHighlighted =
                    selectedEdgeId === edge.id ||
                    hoveredEdgeId === edge.id ||
                    effectiveSelectedId === edge.source_entity_id ||
                    effectiveSelectedId === edge.target_entity_id;
                  const showEdgeLabel =
                    !isDense ||
                    showAllLabels ||
                    selectedEdgeId === edge.id ||
                    hoveredEdgeId === edge.id;
                  const edgeLabelWidth = Math.max(84, edge.relation_type.length * 6.4 + 14);

                  return (
                    <g
                      key={edge.id}
                      className="graph-edge"
                      style={{ cursor: "pointer" }}
                      onMouseEnter={() => setHoveredEdgeId(edge.id)}
                      onMouseLeave={() => setHoveredEdgeId((prev) => (prev === edge.id ? null : prev))}
                      onClick={() => setSelectedEdgeId(edge.id)}
                    >
                      <line
                        x1={x1}
                        y1={y1}
                        x2={x2}
                        y2={y2}
                        stroke={
                          isHighlighted
                            ? "#e4e4e7"
                            : isDense
                              ? "rgba(255, 255, 255, 0.08)"
                              : "rgba(255, 255, 255, 0.16)"
                        }
                        strokeWidth={isHighlighted ? 2 : 1.15}
                        markerEnd={isHighlighted ? "url(#arrow-active)" : "url(#arrow-default)"}
                      />
                      {showEdgeLabel ? (
                        <>
                          <rect
                            x={mx - edgeLabelWidth / 2}
                            y={my - 10}
                            width={edgeLabelWidth}
                            height={18}
                            rx={5}
                            fill="#09090b"
                            stroke={
                              isHighlighted
                                ? "rgba(255, 255, 255, 0.38)"
                                : "rgba(255, 255, 255, 0.12)"
                            }
                            strokeWidth={1}
                          />
                          <text
                            x={mx}
                            y={my + 3}
                            textAnchor="middle"
                            fontSize="10"
                            fontFamily="Geist Mono, monospace"
                            fill={isHighlighted ? "#fafafa" : "#a1a1aa"}
                          >
                            {edge.relation_type}
                          </text>
                        </>
                      ) : null}
                    </g>
                  );
                })}

                {positioned.map(({ entity, x, y }) => {
                  const isSelected = effectiveSelectedId === entity.id;
                  const radius = isSelected ? 27 : 23;
                  const initials = entity.canonical_name
                    .split(/\s+/)
                    .slice(0, 2)
                    .map((part) => part[0]?.toUpperCase() ?? "")
                    .join("");
                  return (
                    <g
                      key={entity.id}
                      className="graph-node"
                      transform={`translate(${x}, ${y})`}
                      style={{ cursor: "pointer" }}
                      onClick={() => selectEntity(entity.id)}
                    >
                      <circle
                        r={radius}
                        fill={isSelected ? "#18181b" : "#0a0a0c"}
                        stroke={isSelected ? "#fafafa" : nodeStroke(entity.entity_type)}
                        strokeWidth={isSelected ? 2.2 : 1.4}
                      />
                      {entity.image_url ? (
                        <image
                          href={entity.image_url}
                          x={-radius + 1}
                          y={-radius + 1}
                          width={(radius - 1) * 2}
                          height={(radius - 1) * 2}
                          clipPath={`url(#node-clip-${entity.id})`}
                          preserveAspectRatio="xMidYMid slice"
                        />
                      ) : (
                        <text y={4} textAnchor="middle" fontSize="11" fontWeight="600" fill="#fafafa">
                          {initials}
                        </text>
                      )}
                      <text
                        y={radius + 16}
                        textAnchor="middle"
                        fontSize="11.5"
                        fontWeight="500"
                        fill="#fafafa"
                        stroke="#000000"
                        strokeWidth={4}
                        paintOrder="stroke"
                      >
                        {entity.canonical_name}
                      </text>
                      <text
                        y={radius + 31}
                        textAnchor="middle"
                        fontSize="10"
                        fontFamily="Geist Mono, monospace"
                        fill="#71717a"
                        stroke="#000000"
                        strokeWidth={3}
                        paintOrder="stroke"
                      >
                        {entity.introduced_unit_label}
                      </text>
                    </g>
                  );
                })}
              </svg>
            )}
          </div>
        </div>

        <aside className="panel graph-inspector-panel" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <h3 className="panel-title">Inspector</h3>

          {selectedEdge ? (
            <div className="citation-card citation-card-active">
              <div className="panel-header" style={{ marginBottom: 6 }}>
                <span className="pill pill-accent">{selectedEdge.relation_type}</span>
                <span className="pill">{selectedEdge.revealed_unit_label}</span>
              </div>
              <p style={{ margin: "0 0 6px", fontWeight: 600 }}>
                {entityById.get(selectedEdge.source_entity_id)?.canonical_name ?? "?"} &rarr;{" "}
                {entityById.get(selectedEdge.target_entity_id)?.canonical_name ?? "?"}
              </p>
              <p className="muted-note" style={{ color: "var(--text-primary)" }}>
                {selectedEdge.summary}
              </p>
            </div>
          ) : null}

          {selectedEntity ? (
            <div className="citation-card">
              <div className="inspector-entity-head">
                <CharacterAvatar
                  imageUrl={selectedEntity.image_url}
                  name={selectedEntity.canonical_name}
                  size="lg"
                />
                <div style={{ minWidth: 0, flex: 1 }}>
                  <div className="panel-header" style={{ marginBottom: 4 }}>
                    <strong style={{ fontSize: "0.95rem" }}>{selectedEntity.canonical_name}</strong>
                    <span className="pill">{selectedEntity.entity_type}</span>
                  </div>
                  <p className="muted-note" style={{ margin: 0 }}>
                    Introduced at <strong>{selectedEntity.introduced_unit_label}</strong>
                  </p>
                </div>
              </div>
              <p
                style={{
                  margin: "10px 0 0",
                  lineHeight: 1.55,
                  fontSize: "0.84rem",
                  color: "var(--text-primary)",
                }}
              >
                {selectedEntity.description || "No description recorded up to this unit."}
              </p>
            </div>
          ) : (
            <p className="muted-note">Select any node or link to inspect details.</p>
          )}

          <div className="inspector-links-section">
            <div className="muted-note" style={{ fontWeight: 500, marginBottom: 8 }}>
              Links ({connectedRelations.length})
            </div>
            <div className="inspector-links-list">
              {connectedRelations.map((edge) => {
                const sourceName = entityById.get(edge.source_entity_id)?.canonical_name ?? "?";
                const targetName = entityById.get(edge.target_entity_id)?.canonical_name ?? "?";
                return (
                  <div
                    key={edge.id}
                    className={`citation-card ${selectedEdgeId === edge.id ? "citation-card-active" : ""}`}
                    onClick={() => setSelectedEdgeId(edge.id)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") setSelectedEdgeId(edge.id);
                    }}
                  >
                    <div className="panel-header" style={{ marginBottom: 4 }}>
                      <span
                        style={{
                          fontFamily: "var(--font-mono)",
                          fontSize: "0.73rem",
                          color: "var(--text-primary)",
                        }}
                      >
                        {sourceName} &rarr; {edge.relation_type} &rarr; {targetName}
                      </span>
                      <span className="pill">{edge.revealed_unit_label}</span>
                    </div>
                    <p className="muted-note">{edge.summary}</p>
                  </div>
                );
              })}
            </div>
          </div>
        </aside>
      </div>

      {characters.length > 0 ? (
        <section className="panel" aria-label="Characters roster">
          <div className="panel-header" style={{ marginBottom: 14 }}>
            <div>
              <h3 className="panel-title">Characters Introduced So Far ({characters.length})</h3>
              <p className="muted-note">
                Only characters revealed up to <strong>{currentUnit?.label ?? "—"}</strong> appear
                here.
              </p>
            </div>
          </div>

          <div className="characters-grid">
            {characters.map((character) => {
              const active = effectiveSelectedId === character.id;
              return (
                <button
                  key={character.id}
                  type="button"
                  className={`character-card ${active ? "character-card-active" : ""}`}
                  onClick={() => selectEntity(character.id)}
                >
                  <CharacterAvatar
                    imageUrl={character.image_url}
                    name={character.canonical_name}
                    size="xl"
                  />
                  <div className="character-card-body">
                    <div className="panel-header" style={{ marginBottom: 6 }}>
                      <strong style={{ fontSize: "0.95rem" }}>{character.canonical_name}</strong>
                      <span className="pill">{character.introduced_unit_label}</span>
                    </div>
                    <p className="character-card-desc">
                      {character.description || "Introduced in this part of the story."}
                    </p>
                  </div>
                </button>
              );
            })}
          </div>
        </section>
      ) : null}
    </div>
  );
}
