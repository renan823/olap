package weather

import (
	"codelab/backend/internal/domain"
	"encoding/json"
	"net/url"
	"testing"
)

func TestParseKeepsRainAndObservationTime(t *testing.T) {
	var response domain.ApiResp
	err := json.Unmarshal([]byte(`{"current":{"time":1791597600,"interval":900,"rain":2.5,"temperature_2m":0,"weather_code":61,"is_day":0}}`), &response)
	if err != nil {
		t.Fatal(err)
	}
	row, err := parse(&response, 7)
	if err != nil {
		t.Fatal(err)
	}
	if row.RainVolume == nil || *row.RainVolume != 2.5 || row.RainProbability != nil {
		t.Fatal("rain is not probability")
	}
	if row.Temperature == nil || *row.Temperature != 0 || row.Humidity != nil {
		t.Fatal("null/zero lost")
	}
	if row.ObservedAt.Unix() != 1791597600 || row.CollectedFrom != 7 {
		t.Fatal("observation identity lost")
	}
	if row.IsDay == nil || *row.IsDay {
		t.Fatal("night not preserved")
	}
}

func TestParseRejectsMissingCurrent(t *testing.T) {
	for _, response := range []*domain.ApiResp{nil, {}, {Current: &domain.ApiCurrent{}}} {
		if _, err := parse(response, 1); err == nil {
			t.Fatal("missing observation accepted")
		}
	}
}

func TestWeatherURLReplacesOldParameters(t *testing.T) {
	for _, base := range []string{"https://example.com/forecast", "https://example.com/forecast?current=rain&timeformat=iso8601"} {
		result, err := weatherURL(base, -22, -47)
		if err != nil {
			t.Fatal(err)
		}
		u, _ := url.Parse(result)
		if u.Query().Get("current") != currentVariables || u.Query().Get("latitude") != "-22" || u.Query().Get("timeformat") != "unixtime" {
			t.Fatal(result)
		}
	}
}
