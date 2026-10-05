CREATE TABLE IF NOT EXISTS bus_stops(
	id INTEGER NOT NULL,
	name VARCHAR(255) NOT NULL,
	lat DOUBLE NOT NULL,
	lng DOUBLE NOT NULL,

	-- PK
	CONSTRAINT pk_bus_stops
	PRIMARY KEY (id)
);

CREATE INDEX bus_stops_search_idx
ON bus_stops USING GIN(to_tsvector('portuguese', name));
