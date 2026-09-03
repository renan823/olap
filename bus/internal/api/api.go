package api

type VehicleAPIResponse struct {
	VehicleID     string  `json:"vehicleId" parquet:"vehicle_id"`
	PositionTime  string  `json:"positionTime" parquet:"position_time"`
	Lat           float32 `json:"lat" parquet:"lat"`
	Lng           float32 `json:"lng" parquet:"lng"`
	PercTravelled int     `json:"percTravelled" parquet:"perc_travelled"`
	Heading       int     `json:"heading" parquet:"heading"`
	StartTime     string  `json:"startTime" parquet:"start_time"`
	Delay         int     `json:"delay" parquet:"delay"`
	Seq           int     `json:"seq" parquet:"sec"`
}

type VehicleAPIRequest struct {
	RouteID string
	TripID  string
}
