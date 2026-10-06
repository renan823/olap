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
	Seq           int     `json:"seq" parquet:"seq"`
	TripID        string  `parquet:"trip_id"` // preenchido pelo worker a partir do request
	RouteID       string  `parquet:"route_id"`
}

type VehicleAPIRequest struct {
	RouteID string
	TripID  string
}

type StopResponse struct {
	StopID int64   `json:"stopId"`
	Lat    float64 `json:"lat"`
	Lng    float64 `json:"lng"`
	Name   string  `json:"name"`
	Int    int     `json:"int"`
	Wait   int     `json:"wait"`
}

type TripDetailsResponse struct {
	TripName  string         `json:"tripName"`
	RouteName string         `json:"routeName"`
	Shape     string         `json:"shape"`
	Stops     []StopResponse `json:"stops"`
}

type TimetableTrip struct {
	TripID      int64  `json:"tripId"`
	TripDesc    string `json:"tripDesc"`
	DirectionID int    `json:"directionId"`
}

type TimetableDeparture struct {
	Dep   string `json:"dep"`
	Arr   string `json:"arr"`
	Extra bool   `json:"extra"`
	Seq   int    `json:"seq"`
}

type TimetableService struct {
	ServiceID  int64                `json:"serviceId"`
	Desc       string               `json:"desc"`
	Start      string               `json:"start"`
	End        string               `json:"end"`
	Days       []bool               `json:"days"`
	Departures []TimetableDeparture `json:"departures"`
}

type TimetableDirection struct {
	DirectionID int                `json:"directionId"`
	Desc        string             `json:"desc"`
	Services    []TimetableService `json:"services"`
}

type TimetableResponse struct {
	RouteID   int64  `json:"routeId"`
	ShortName string `json:"shortName"`
	LongName  string `json:"longName"`
	AC        bool   `json:"ac"`
	Timetable struct {
		Directions []TimetableDirection `json:"directions"`
		Trips      []TimetableTrip      `json:"trips"`
	} `json:"timetable"`
}

// Route é o registro salvo em routes.parquet
type Route struct {
	RouteID     string `parquet:"route_id"`
	ShortName   string `parquet:"short_name"`
	LongName    string `parquet:"long_name"`
	TripID      string `parquet:"trip_id"`
	TripDesc    string `parquet:"trip_desc"`
	DirectionID int    `parquet:"direction_id"`
	AC          bool   `parquet:"ac"`
}

// Schedule é o registro salvo em schedules.parquet
// days[0]=dom, [1]=seg, ..., [6]=sáb (convenção JS Date.getDay)
type Schedule struct {
	RouteID     string `parquet:"route_id"`
	DirectionID int    `parquet:"direction_id"`
	ServiceID   int64  `parquet:"service_id"`
	ServiceDesc string `parquet:"service_desc"`
	ValidFrom   string `parquet:"valid_from"`
	ValidTo     string `parquet:"valid_to"`
	Sun         bool   `parquet:"sun"`
	Mon         bool   `parquet:"mon"`
	Tue         bool   `parquet:"tue"`
	Wed         bool   `parquet:"wed"`
	Thu         bool   `parquet:"thu"`
	Fri         bool   `parquet:"fri"`
	Sat         bool   `parquet:"sat"`
	DepTime     string `parquet:"dep_time"`
	ArrTime     string `parquet:"arr_time"`
	Extra       bool   `parquet:"extra"`
}

// Shape é o registro salvo em shapes.parquet
type Shape struct {
	TripID       string `parquet:"trip_id"`
	ShapeEncoded string `parquet:"shape_encoded"`
}

// Stop é o registro achatado salvo em stops.parquet
type Stop struct {
	StopID int64   `parquet:"stop_id"`
	Name   string  `parquet:"name"`
	Lat    float64 `parquet:"lat"`
	Lng    float64 `parquet:"lng"`
}

// RouteStop é o registro salvo em route_stops.parquet
type RouteStop struct {
	RouteID     string `parquet:"route_id"`
	TripID      string `parquet:"trip_id"`
	StopID      int64  `parquet:"stop_id"`
	Position    int    `parquet:"position"`
	IntSeconds  int    `parquet:"int_seconds"`
	WaitSeconds int    `parquet:"wait_seconds"`
}
