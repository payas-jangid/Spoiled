import { useEffect, useMemo, useState } from "react";
import { GitFork, Info, RefreshCw, Sparkles } from "lucide-react";
import { fetchCharacterGraph } from "../../api/client";
import type { EntityNode, MediaTitle, MediaUnit, RelationEdge, StoryGraph } from "../../types/api";

interface CharacterGraphPanelProps {
  title: MediaTitle | null;
  currentUnit: MediaUnit | null;
}

interface PositionedNode {
  entity: EntityNode;
  x: number;
  y: number;
}

function nodeColors(entityType: string): { fill: string; stroke: string; badgeClass: string } {
  if (entityType === "location") {
    return { fill: "rgba(56, 189, 248, 0.16)", stroke: "#38bdf8", badgeClass: "pill-sky" };
  }
  if (entityType === "artifact") {
    return { fill: "rgba(16, 185, 129, 0.16)", stroke: "#10b981", badgeClass: "pill-emerald" };
  }
  return { fill: "rgba(245, 158, 11, 0.18)", stroke: "#f59e0b", badgeClass: "pill-amber" };
}

function layoutNodes(entities: EntityNode[], width = 760, height = 440): PositionedNode[] {
  const count = entities.length;
  if (count === 0) return [];
  if (count === 1) {
    return [{ entity: entities[0], x: width / 2, y: height / 2 }];
  }

  const cx = width / 2;
  const cy = height / 2;
  const rx = Math.min(265, width * 0.36);
  const ry = Math.min(165, height * 0.37);

  return entities.map((entity, index) => {
    const angle = (2 * Math.PI * index) / count - Math.PI / 2;
    return {
      entity,
      x: cx + rx * Math.cos(angle),
      y: cy + ry * Math.sin(angle),
    };
  });
}

export function CharacterGraphPanel({ title, currentUnit }: CharacterGraphPanelProps) {
  const [graph, setGraph] = useState<StoryGraph | null>(null);
  const [selectedEntityId, setSelectedEntityId] = useState<string | null>(null);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    if (!title || !currentUnit) {
      setGraph(null);
      return;
    }

    setLoading(true);
    setError(null);
    fetchCharacterGraph(title.slug, currentUnit.unit_order, currentUnit.label)
      .then((data) => {
        if (cancelled) return;
        setGraph(data);
        setSelectedEdgeId(null);
        setSelectedEntityId((prev) =>
          prev && data.entities.some((e) => e.id === prev) ? prev : data.entities[0]?.id ?? null
        );
      })
      .catch((err: Error) => {
        if (cancelled) return;
        setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [title?.slug, currentUnit?.unit_order, currentUnit?.label]);

  const positioned = useMemo(() => layoutNodes(graph?.entities ?? []), [graph?.entities]);
  const posById = useMemo(
    () => new Map(positioned.map((item) => [item.entity.id, item])),
    [positioned]
  );
  const entityById = useMemo(
    () => new Map((graph?.entities ?? []).map((e) => [e.id, e])),
    [graph?.entities]
  );

  const selectedEntity = selectedEntityId ? entityById.get(selectedEntityId) ?? null : null;
  const selectedEdge: RelationEdge | null =
    selectedEdgeId && graph ? graph.relations.find((r) => r.id === selectedEdgeId) ?? null : null;

  const connectedRelations = useMemo(() => {
    if (!graph || !selectedEntity) return [];
    return graph.relations.filter(
      (r) => r.source_entity_id === selectedEntity.id || r.target_entity_id === selectedEntity.id
    );
  }, [graph, selectedEntity]);

  return (
    <div className="graph-layout">
      <div className="panel" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <div className="scrubber-header">
          <div>
            <h2 style={{ margin: 0, fontSize: "1.08rem", fontFamily: "var(--font-display)" }}>
              Progress-Gated Character &amp; Entity Graph
            </h2>
            <p className="muted-note">
              Facts &amp; secrets unlock chronologically as you advance the episode slider (
              {graph?.entities.length ?? 0} nodes, {graph?.relations.length ?? 0} active links)
            </p>
          </div>
          {loading ? (
            <span className="pill">
              <RefreshCw size={13} /> Syncing...
            </span>
          ) : (
            <span className="pill pill-amber">
              <GitFork size={13} /> Snapshot: {currentUnit?.label ?? "—"}
            </span>
          )}
        </div>

        {error ? <p className="pill pill-rose">{error}</p> : null}

        <div className="graph-canvas-wrap">
          {positioned.length === 0 ? (
            <div style={{ height: 460, display: "grid", placeItems: "center", padding: 24 }}>
              <p className="muted-note">
                {loading
                  ? "Loading character graph snapshot..."
                  : "No extracted character graph entities are visible up to this unit yet."}
              </p>
            </div>
          ) : (
            <svg
              className="graph-svg"
              viewBox="0 0 760 440"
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
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="rgba(148, 163, 184, 0.7)" />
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
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#f59e0b" />
                </marker>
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
                const mx = (x1 + x2) / 2;
                const my = (y1 + y2) / 2 + (idx % 2 === 0 ? -8 : 10);

                const isHighlighted =
                  selectedEdgeId === edge.id ||
                  selectedEntityId === edge.source_entity_id ||
                  selectedEntityId === edge.target_entity_id;

                return (
                  <g
                    key={edge.id}
                    style={{ cursor: "pointer" }}
                    onClick={() => setSelectedEdgeId(edge.id)}
                  >
                    <line
                      x1={x1}
                      y1={y1}
                      x2={x2}
                      y2={y2}
                      stroke={isHighlighted ? "#f59e0b" : "rgba(148, 163, 184, 0.42)"}
                      strokeWidth={isHighlighted ? 2.4 : 1.5}
                      markerEnd={isHighlighted ? "url(#arrow-active)" : "url(#arrow-default)"}
                    />
                    {(() => {
                      const edgeLabelWidth = Math.max(84, edge.relation_type.length * 6.4 + 14);
                      return (
                        <rect
                          x={mx - edgeLabelWidth / 2}
                          y={my - 10}
                          width={edgeLabelWidth}
                          height={18}
                          rx={6}
                          fill="#0b0d12"
                          stroke={isHighlighted ? "#f59e0b" : "rgba(148, 163, 184, 0.25)"}
                          strokeWidth={1}
                        />
                      );
                    })()}
                    <text
                      x={mx}
                      y={my + 3}
                      textAnchor="middle"
                      fontSize="10"
                      fontFamily="JetBrains Mono, monospace"
                      fill={isHighlighted ? "#fcd34d" : "#a1abc0"}
                    >
                      {edge.relation_type}
                    </text>
                  </g>
                );
              })}

              {positioned.map(({ entity, x, y }) => {
                const palette = nodeColors(entity.entity_type);
                const isSelected = selectedEntityId === entity.id;
                const initials = entity.canonical_name
                  .split(/\s+/)
                  .slice(0, 2)
                  .map((part) => part[0]?.toUpperCase() ?? "")
                  .join("");
                return (
                  <g
                    key={entity.id}
                    transform={`translate(${x}, ${y})`}
                    style={{ cursor: "pointer" }}
                    onClick={() => {
                      setSelectedEntityId(entity.id);
                      setSelectedEdgeId(null);
                    }}
                  >
                    <circle
                      r={isSelected ? 26 : 22}
                      fill={palette.fill}
                      stroke={isSelected ? "#f8fafc" : palette.stroke}
                      strokeWidth={isSelected ? 3 : 2}
                    />
                    <text
                      y={4}
                      textAnchor="middle"
                      fontSize="11"
                      fontWeight="700"
                      fill="#f8fafc"
                    >
                      {initials}
                    </text>
                    <text
                      y={40}
                      textAnchor="middle"
                      fontSize="11.5"
                      fontWeight="700"
                      fill="#f8fafc"
                      stroke="#0b0d12"
                      strokeWidth={4}
                      paintOrder="stroke"
                    >
                      {entity.canonical_name}
                    </text>
                    <text
                      y={55}
                      textAnchor="middle"
                      fontSize="10"
                      fontFamily="JetBrains Mono, monospace"
                      fill="#a1abc0"
                      stroke="#0b0d12"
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

      <aside className="panel" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <h3 style={{ margin: 0, fontSize: "1rem", fontFamily: "var(--font-display)" }}>
          <Info size={16} style={{ verticalAlign: "text-bottom", marginRight: 6 }} />
          Entity &amp; Relationship Inspector
        </h3>

        {selectedEdge ? (
          <div className="citation-card citation-card-active">
            <div className="scrubber-header" style={{ marginBottom: 6 }}>
              <span className="pill pill-amber">{selectedEdge.relation_type}</span>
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
            <div className="scrubber-header" style={{ marginBottom: 6 }}>
              <strong style={{ fontSize: "1rem" }}>{selectedEntity.canonical_name}</strong>
              <span className={`pill ${nodeColors(selectedEntity.entity_type).badgeClass}`}>
                {selectedEntity.entity_type}
              </span>
            </div>
            <p className="muted-note" style={{ marginBottom: 8 }}>
              First visible at <strong>{selectedEntity.introduced_unit_label}</strong>
            </p>
            <p style={{ margin: 0, lineHeight: 1.5, fontSize: "0.86rem" }}>
              {selectedEntity.description || "No character bio recorded up to this unit."}
            </p>
          </div>
        ) : (
          <p className="muted-note">Select a node or edge on the graph to inspect details.</p>
        )}

        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <div className="muted-note" style={{ fontWeight: 600 }}>
            <Sparkles size={13} style={{ verticalAlign: "text-bottom", marginRight: 5 }} />
            Active Relationships ({connectedRelations.length})
          </div>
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
                <div className="scrubber-header" style={{ marginBottom: 4 }}>
                  <span style={{ fontFamily: "var(--font-mono)", fontSize: "0.75rem", color: "#fcd34d" }}>
                    {sourceName} &mdash;[{edge.relation_type}]&rarr; {targetName}
                  </span>
                  <span className="pill">{edge.revealed_unit_label}</span>
                </div>
                <p className="muted-note">{edge.summary}</p>
              </div>
            );
          })}
        </div>
      </aside>
    </div>
  );
}
