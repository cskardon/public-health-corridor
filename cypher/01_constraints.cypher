// 01_constraints.cypher
// Uniqueness constraints (these also create the indexes the loads rely on).
// Neo4j 5.x syntax. Run once, before the load scripts.

CREATE CONSTRAINT region_code IF NOT EXISTS FOR (n:Region) REQUIRE n.code IS UNIQUE;
CREATE CONSTRAINT icb_code IF NOT EXISTS FOR (n:ICB) REQUIRE n.code IS UNIQUE;
CREATE CONSTRAINT provider_code IF NOT EXISTS FOR (n:Provider) REQUIRE n.code IS UNIQUE;
CREATE CONSTRAINT commissioner_code IF NOT EXISTS FOR (n:Commissioner) REQUIRE n.code IS UNIQUE;
CREATE CONSTRAINT specialty_code IF NOT EXISTS FOR (n:Specialty) REQUIRE n.code IS UNIQUE;
CREATE CONSTRAINT day_date IF NOT EXISTS FOR (n:Day) REQUIRE n.date IS UNIQUE;
CREATE CONSTRAINT month_month IF NOT EXISTS FOR (n:Month) REQUIRE n.month IS UNIQUE;
