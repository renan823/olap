package domain

// Ponteiros distinguem uma medida ausente de zero.
type ApiCurrent struct {
	Temperature2m       *float32     `json:"temperature_2m"`
	RelativeHumidity2m  *float32     `json:"relative_humidity_2m"`
	ApparentTemperature *float32     `json:"apparent_temperature"`
	Precipitation       *float32     `json:"precipitation"`
	Rain                *float32     `json:"rain"`
	Showers             *float32     `json:"showers"`
	Snowfall            *float32     `json:"snowfall"`
	CloudCover          *float32     `json:"cloud_cover"`
	PressureMSL         *float32     `json:"pressure_msl"`
	SurfacePressure     *float32     `json:"surface_pressure"`
	WindSpeed10m        *float32     `json:"wind_speed_10m"`
	WindDirection10m    *float32     `json:"wind_direction_10m"`
	WindGusts10m        *float32     `json:"wind_gusts_10m"`
	IsDay               *int         `json:"is_day"`
	Code                *WeatherCode `json:"weather_code"`
	Time                int64        `json:"time"`
	Interval            int          `json:"interval"`
}

type ApiResp struct {
	Current   *ApiCurrent `json:"current"`
	Latitude  float64     `json:"latitude"`
	Longitude float64     `json:"longitude"`
	Elevation float64     `json:"elevation"`
	Error     bool        `json:"error"`
	Reason    string      `json:"reason"`
}
