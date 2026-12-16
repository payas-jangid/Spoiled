import http from "k6/http";
import { check } from "k6";
import { Trend } from "k6/metrics";

const BASE_URL = __ENV.BASE_URL || "http://host.docker.internal:18006";
const RUN_ID = Date.now();

const cachedQaTrend = new Trend("spoiled_cached_qa_ms", true);
const hybridRagTrend = new Trend("spoiled_hybrid_rag_ms", true);
const graphTrend = new Trend("spoiled_graph_ms", true);

export const options = {
  scenarios: {
    cached_qa: {
      executor: "constant-vus",
      exec: "runCachedQa",
      vus: 20,
      duration: "15s",
      startTime: "0s",
    },
    hybrid_rag_uncached: {
      executor: "constant-vus",
      exec: "runHybridRag",
      vus: 15,
      duration: "15s",
      startTime: "16s",
    },
    character_graph: {
      executor: "constant-vus",
      exec: "runCharacterGraph",
      vus: 20,
      duration: "15s",
      startTime: "32s",
    },
  },
  thresholds: {
    http_req_failed: ["rate<0.01"],
    checks: ["rate>0.99"],
    spoiled_cached_qa_ms: ["p(95)<100"],
    spoiled_hybrid_rag_ms: ["p(95)<150"],
    spoiled_graph_ms: ["p(95)<250"],
  },
};

export function setup() {
  // Warm Redis cache for the cached_qa scenario.
  const res = http.post(
    `${BASE_URL}/api/v1/titles/clockwork-paradox/ask`,
    JSON.stringify({
      query: "Who is Julian?",
      unit_order: 10003,
      stream: false,
    }),
    { headers: { "Content-Type": "application/json" } }
  );
  check(res, { "warmup status 200": (r) => r.status === 200 });
}

export function runCachedQa() {
  const res = http.post(
    `${BASE_URL}/api/v1/titles/clockwork-paradox/ask`,
    JSON.stringify({
      query: "Who is Julian?",
      unit_order: 10003,
      stream: false,
    }),
    { headers: { "Content-Type": "application/json" } }
  );
  cachedQaTrend.add(res.timings.duration);
  check(res, {
    "cached QA 200": (r) => r.status === 200,
    "served from Redis cache": (r) => r.json("cached") === true,
  });
}

const HYBRID_QUERIES = [
  "What word was written in blood on the wall?",
  "What rolled onto the floor beneath Drebber's body?",
  "Which inspectors joined Holmes at Lauriston Gardens?",
  "What chemical test did Holmes discover?",
];

export function runHybridRag() {
  const baseQuery = HYBRID_QUERIES[(__VU + __ITER) % HYBRID_QUERIES.length];
  // Append unique tag so each iteration bypasses Redis cache and exercises Postgres pgvector + tsvector.
  const uniqueQuery = `${baseQuery} ref${RUN_ID}_${__VU}_${__ITER}`;
  const res = http.post(
    `${BASE_URL}/api/v1/titles/study-in-scarlet/ask`,
    JSON.stringify({
      query: uniqueQuery,
      unit_order: 3,
      stream: false,
    }),
    { headers: { "Content-Type": "application/json" } }
  );
  hybridRagTrend.add(res.timings.duration);
  check(res, {
    "hybrid RAG 200": (r) => r.status === 200,
    "zero cache bypass ok": (r) => r.json("cached") === false,
  });
}

export function runCharacterGraph() {
  const res = http.get(
    `${BASE_URL}/api/v1/titles/clockwork-paradox/graph?unit_order=10003`
  );
  graphTrend.add(res.timings.duration);
  check(res, {
    "graph 200": (r) => r.status === 200,
    "Mateo hidden at S01E03": (r) =>
      r.json("entities").every((e) => e.canonical_name !== "Mateo"),
  });
}
