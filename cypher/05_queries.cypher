// 05_queries.cypher
// Demo queries. Each block starts with "// name: <id>" and is a single statement.
// demo.ipynb reads this file, so edit queries here and both Neo4j Browser and the notebook stay in step.
// In Neo4j Browser, run one block at a time. For parameterised blocks run the :param line first.

// name: graph_node_counts
MATCH (n)
UNWIND labels(n) AS label
RETURN label, count(*) AS nodes
ORDER BY nodes DESC;

// name: graph_relationship_counts
MATCH ()-[r]->()
RETURN type(r) AS relationship, count(*) AS relationships
ORDER BY relationships DESC;

// name: corridor_by_region
// Sum of trust monthly averages per region. Trusts that did not submit are absent from the sums.
MATCH (r:Region)<-[:IN_REGION]-(:ICB)<-[:IN_ICB]-(p:AcuteTrust)-[m:MONTHLY_AVERAGE]->(mo:Month)
RETURN mo.month AS month,
       r.name AS region,
       sum(m.ed) AS ed_corridor_care,
       sum(m.bedTotal) AS bed_corridor_care,
       count(m.ed) AS trusts_reporting
ORDER BY month, ed_corridor_care DESC;

// name: top_trusts_ed
MATCH (i:ICB)<-[:IN_ICB]-(p:AcuteTrust)-[m:MONTHLY_AVERAGE]->(mo:Month)
WHERE m.ed IS NOT NULL
RETURN mo.month AS month,
       p.name AS trust,
       i.name AS icb,
       m.ed AS ed_corridor_care,
       m.bedTotal AS bed_corridor_care
ORDER BY ed_corridor_care DESC
LIMIT 10;

// name: daily_trend
MATCH (:AcuteTrust)-[r:REPORTED_ON]->(d:Day)
RETURN toString(d.date) AS date,
       sum(r.ed) AS ed_corridor_care,
       sum(r.bedTotal) AS bed_corridor_care,
       count(r.ed) AS trusts_submitting
ORDER BY date;

// name: pressure_vs_waits
// Corridor care and the elective waiting list side by side for the same trust and month.
MATCH (p:AcuteTrust)-[m:MONTHLY_AVERAGE]->(mo:Month)
WHERE m.ed IS NOT NULL
MATCH (p)-[w:WAITING_FOR]->(:Specialty)
WHERE w.month = mo.month
WITH p, mo, m, sum(w.total) AS waiting, sum(w.over18) AS over18, sum(w.over52) AS over52
WHERE waiting > 0
RETURN mo.month AS month,
       p.name AS trust,
       m.ed AS ed_corridor_care,
       m.bedTotal AS bed_corridor_care,
       waiting,
       round(100.0 * (waiting - over18) / waiting, 1) AS pct_within_18_weeks,
       over52
ORDER BY ed_corridor_care DESC
LIMIT 15;

// name: trust_deep_dive
// :param trust => 'Cambridge University'
MATCH (p:Provider)-[w:WAITING_FOR]->(s:Specialty)
WHERE toLower(p.name) CONTAINS toLower($trust) AND w.total > 0
RETURN p.name AS provider,
       w.month AS month,
       s.name AS specialty,
       w.total AS waiting,
       w.over52 AS over52,
       round(100.0 * (w.total - w.over18) / w.total, 1) AS pct_within_18_weeks
ORDER BY waiting DESC
LIMIT 15;

// name: cross_icb_flows
// Where patients commissioned by one ICB are waiting at a provider in a different ICB.
MATCH (c:Commissioner)-[:IN_ICB]->(ci:ICB),
      (c)-[f:REFERS_TO]->(p:Provider)-[:IN_ICB]->(pi:ICB)
WHERE ci <> pi
RETURN ci.name AS commissioning_icb,
       pi.name AS provider_icb,
       sum(f.total) AS patients_waiting,
       sum(f.over52) AS waiting_over_52_weeks
ORDER BY patients_waiting DESC
LIMIT 15;

// name: acute_trusts_missing_rtt
// Trusts in the corridor care file with no RTT waiting-list rows (check why before presenting).
MATCH (p:AcuteTrust)
WHERE NOT EXISTS { (p)-[:WAITING_FOR]->(:Specialty) }
RETURN p.code AS code, p.name AS trust
ORDER BY code;

// name: gds_project
// Needs the Graph Data Science (GDS) plugin. Undirected projection weighted by patients waiting.
CALL gds.graph.project(
  'referrals',
  ['Commissioner', 'Provider'],
  {REFERS_TO: {orientation: 'UNDIRECTED', properties: ['total']}}
);

// name: gds_communities
// Louvain community detection: natural "catchments" formed by where commissioned patients wait.
CALL gds.louvain.stream('referrals', {relationshipWeightProperty: 'total'})
YIELD nodeId, communityId
WITH gds.util.asNode(nodeId) AS n, communityId
RETURN communityId,
       count(*) AS nodes,
       sum(CASE WHEN n:Provider THEN 1 ELSE 0 END) AS providers,
       collect(CASE WHEN n:AcuteTrust THEN n.name END)[..3] AS sample_trusts
ORDER BY nodes DESC
LIMIT 10;

// name: gds_drop
CALL gds.graph.drop('referrals', false);
