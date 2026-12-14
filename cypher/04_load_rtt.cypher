// 04_load_rtt.cypher
// Referral to Treatment (RTT) incomplete pathways (the waiting list), October 2026.
// Needs rtt_waiting.csv and rtt_flows.csv in the Neo4j import folder.
// In Neo4j Browser, put :auto in front of each statement that uses IN TRANSACTIONS.

// Provider -> Specialty waiting list, split by how long patients have waited
LOAD CSV WITH HEADERS FROM 'file:///rtt_waiting.csv' AS row
CALL {
  WITH row
  MATCH (p:Provider {code: row.provider_code})
  MERGE (s:Specialty {code: row.specialty_code})
  SET s.name = row.specialty_name
  MERGE (p)-[w:WAITING_FOR {month: row.month}]->(s)
  SET w.total = toInteger(row.total),
      w.within18 = toInteger(row.within18),
      w.over18 = toInteger(row.over18),
      w.over52 = toInteger(row.over52),
      w.over104 = toInteger(row.over104),
      w.unknownClock = toInteger(row.unknown_clock)
} IN TRANSACTIONS OF 2000 ROWS;

// Commissioners (sub-ICB locations) and their parent ICB
LOAD CSV WITH HEADERS FROM 'file:///rtt_flows.csv' AS row
CALL {
  WITH row
  MERGE (c:Commissioner {code: row.commissioner_code})
  SET c.name = row.commissioner_name
  WITH c, row
  WHERE row.commissioner_icb_code IS NOT NULL AND row.commissioner_icb_code <> ''
  MATCH (i:ICB {code: row.commissioner_icb_code})
  MERGE (c)-[:IN_ICB]->(i)
} IN TRANSACTIONS OF 2000 ROWS;

// Commissioner -> Provider: patients commissioned by C who are waiting at P
LOAD CSV WITH HEADERS FROM 'file:///rtt_flows.csv' AS row
CALL {
  WITH row
  MATCH (c:Commissioner {code: row.commissioner_code})
  MATCH (p:Provider {code: row.provider_code})
  MERGE (c)-[r:REFERS_TO {month: row.month}]->(p)
  SET r.total = toInteger(row.total),
      r.over18 = toInteger(row.over18),
      r.over52 = toInteger(row.over52)
} IN TRANSACTIONS OF 2000 ROWS;
