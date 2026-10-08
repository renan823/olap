CREATE TABLE IF NOT EXISTS routes(
	id INTEGER NOT NULL,
	name VARCHAR(255) NOT NULL,
	short_name VARCHAR(10) NOT NULL,
	active BOOLEAN DEFAULT true,

	-- PK
	CONSTRAINT pk_routes
	PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS route_trips(
	route_id INTEGER NOT NULL,
	id INTEGER NOT NULL

	-- PK
	CONSTRAINT pk_route_trips
	PRIMARY KEY (route_id, id),

	-- FKs
	CONSTRAINT fk_route_trips_route_id
	FOREIGN KEY (route_id) REFERENCES routes(id)
	ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS route_stops(
	route_id INTEGER NOT NULL,
	stop_id INTEGER NOT NULL,
	position INTEGER NOT NULL,

	-- PK
	CONSTRAINT pk_route_stops
	PRIMARY KEY (route_id, stop_id, position),

	-- FKs
	CONSTRAINT fk_route_stops_route_id
	FOREIGN KEY (route_id) REFERENCES routes(id)
	ON DELETE CASCADE,

	CONSTRAINT fk_route_stops_stop_id
	FOREIGN KEY (stop_id) REFERENCES bus_stops(id)
	ON DELETE CASCADE
);