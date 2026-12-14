// 02_load_hierarchy.cypher
// Region -> ICB (Integrated Care Board) -> Provider.
// Needs regions.csv, icbs.csv, cc_providers.csv and rtt_providers.csv in the Neo4j import folder.
// Order matters: corridor care providers load first so they keep the NHS England display names
// and the corridor care ICB mapping. RTT-only providers (mostly independent sector) are added after.

LOAD CSV WITH HEADERS FROM 'file:///regions.csv' AS row
MERGE (r:Region {code: row.region_code})
SET r.name = row.region_name;

LOAD CSV WITH HEADERS FROM 'file:///icbs.csv' AS row
MERGE (i:ICB {code: row.icb_code})
SET i.name = row.icb_name
WITH i, row
MATCH (r:Region {code: row.region_code})
MERGE (i)-[:IN_REGION]->(r);

LOAD CSV WITH HEADERS FROM 'file:///cc_providers.csv' AS row
MERGE (p:Provider {code: row.provider_code})
SET p:AcuteTrust,
    p.name = row.provider_name,
    p.providerType = CASE row.provider_type WHEN '' THEN null ELSE row.provider_type END,
    p.hasCorridorData = true
WITH p, row
MATCH (i:ICB {code: row.icb_code})
MERGE (p)-[:IN_ICB]->(i);

LOAD CSV WITH HEADERS FROM 'file:///rtt_providers.csv' AS row
MERGE (p:Provider {code: row.provider_code})
ON CREATE SET p.name = row.provider_name, p.hasCorridorData = false
WITH p, row
WHERE NOT EXISTS { (p)-[:IN_ICB]->(:ICB) }
MATCH (i:ICB {code: row.icb_code})
MERGE (p)-[:IN_ICB]->(i);
