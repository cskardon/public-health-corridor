// 03_load_corridor_care.cypher
// Daily and monthly-average corridor care per provider.
// Needs cc_daily.csv and cc_monthly.csv in the Neo4j import folder.
// A missing submission is stored as an ABSENT property (not zero): the source uses "-" for no
// submission and 0 for no corridor care. Use IS NOT NULL / count(r.ed) to see who actually reported.
// In Neo4j Browser, put :auto in front of each statement that uses IN TRANSACTIONS.

LOAD CSV WITH HEADERS FROM 'file:///cc_daily.csv' AS row
CALL {
  WITH row
  MATCH (p:Provider {code: row.provider_code})
  MERGE (d:Day {date: date(row.date)})
  MERGE (p)-[r:REPORTED_ON]->(d)
  SET r.ed = toIntegerOrNull(row.ed),
      r.bedAdult = toIntegerOrNull(row.bed_adult),
      r.bedPaeds = toIntegerOrNull(row.bed_paeds),
      r.bedTotal = toIntegerOrNull(row.bed_total)
} IN TRANSACTIONS OF 2000 ROWS;

LOAD CSV WITH HEADERS FROM 'file:///cc_monthly.csv' AS row
CALL {
  WITH row
  MATCH (p:Provider {code: row.provider_code})
  MERGE (m:Month {month: row.month})
  MERGE (p)-[r:MONTHLY_AVERAGE]->(m)
  SET r.ed = toIntegerOrNull(row.ed),
      r.bedAdult = toIntegerOrNull(row.bed_adult),
      r.bedPaeds = toIntegerOrNull(row.bed_paeds),
      r.bedTotal = toIntegerOrNull(row.bed_total)
} IN TRANSACTIONS OF 2000 ROWS;
