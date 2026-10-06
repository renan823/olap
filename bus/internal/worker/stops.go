package worker

import (
	"bus-api/internal/api"
	"encoding/json"
	"fmt"
	"net/http"
	"sync"
	"time"

	"github.com/parquet-go/parquet-go"
)

func fetchTimetable(routeID string, client *http.Client) (*api.TimetableResponse, error) {
	url := fmt.Sprintf(
		"https://mobilibus.com/api/timetable?origin=web&v=2&project_id=317&route_id=%s",
		routeID,
	)
	resp, err := client.Get(url)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()

	var data api.TimetableResponse
	if err := json.NewDecoder(resp.Body).Decode(&data); err != nil {
		return nil, err
	}
	return &data, nil
}

func fetchTripDetails(tripID int64, client *http.Client) (*api.TripDetailsResponse, error) {
	url := fmt.Sprintf(
		"https://mobilibus.com/api/trip-details?origin=web&v=2&trip_id=%d",
		tripID,
	)
	resp, err := client.Get(url)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()

	var data api.TripDetailsResponse
	if err := json.NewDecoder(resp.Body).Decode(&data); err != nil {
		return nil, err
	}
	return &data, nil
}

type StopsWorker struct {
	targets []api.VehicleAPIRequest
	client  *http.Client
}

func NewStopsWorker(targets []api.VehicleAPIRequest) *StopsWorker {
	return &StopsWorker{
		targets: targets,
		client:  &http.Client{Timeout: 10 * time.Second},
	}
}

// Run busca paradas de todas as rotas via timetable → trip-details,
// deduplica por stop_id e salva stops, route_stops, routes, schedules e shapes em data/.
// Retorna os VehicleAPIRequests com os trip IDs atuais descobertos via timetable.
func (w *StopsWorker) Run() []api.VehicleAPIRequest {
	routeSet := make(map[string]struct{})
	for _, t := range w.targets {
		routeSet[t.RouteID] = struct{}{}
	}

	type tripRef struct {
		routeID string
		trip    api.TimetableTrip
	}

	type timetableResult struct {
		refs []tripRef
		data *api.TimetableResponse
	}

	timetableCh := make(chan timetableResult, len(routeSet))
	var wg sync.WaitGroup

	for routeID := range routeSet {
		wg.Add(1)
		go func(rid string) {
			defer wg.Done()
			data, err := fetchTimetable(rid, w.client)
			if err != nil {
				fmt.Printf("stops: erro timetable rota %s: %v\n", rid, err)
				return
			}
			refs := make([]tripRef, len(data.Timetable.Trips))
			for i, t := range data.Timetable.Trips {
				refs[i] = tripRef{rid, t}
			}
			timetableCh <- timetableResult{refs, data}
		}(routeID)
	}
	wg.Wait()
	close(timetableCh)

	var allTrips []tripRef
	var routes []api.Route
	var schedules []api.Schedule

	for res := range timetableCh {
		allTrips = append(allTrips, res.refs...)

		for _, t := range res.data.Timetable.Trips {
			routes = append(routes, api.Route{
				RouteID:     fmt.Sprintf("%d", res.data.RouteID),
				ShortName:   res.data.ShortName,
				LongName:    res.data.LongName,
				TripID:      fmt.Sprintf("%d", t.TripID),
				TripDesc:    t.TripDesc,
				DirectionID: t.DirectionID,
				AC:          res.data.AC,
			})
		}

		for _, dir := range res.data.Timetable.Directions {
			for _, svc := range dir.Services {
				var sun, mon, tue, wed, thu, fri, sat bool
				if len(svc.Days) >= 7 {
					sun, mon, tue, wed, thu, fri, sat =
						svc.Days[0], svc.Days[1], svc.Days[2], svc.Days[3],
						svc.Days[4], svc.Days[5], svc.Days[6]
				}
				for _, dep := range svc.Departures {
					schedules = append(schedules, api.Schedule{
						RouteID:     fmt.Sprintf("%d", res.data.RouteID),
						DirectionID: dir.DirectionID,
						ServiceID:   svc.ServiceID,
						ServiceDesc: svc.Desc,
						ValidFrom:   svc.Start,
						ValidTo:     svc.End,
						Sun:         sun,
						Mon:         mon,
						Tue:         tue,
						Wed:         wed,
						Thu:         thu,
						Fri:         fri,
						Sat:         sat,
						DepTime:     dep.Dep,
						ArrTime:     dep.Arr,
						Extra:       dep.Extra,
					})
				}
			}
		}
	}

	type detailResult struct {
		routeID string
		trip    api.TimetableTrip
		details *api.TripDetailsResponse
	}

	detailCh := make(chan detailResult, len(allTrips))
	for _, ref := range allTrips {
		wg.Add(1)
		go func(r tripRef) {
			defer wg.Done()
			details, err := fetchTripDetails(r.trip.TripID, w.client)
			if err != nil {
				fmt.Printf("stops: erro trip-details %d: %v\n", r.trip.TripID, err)
				return
			}
			fmt.Printf("stops: rota %s trip %d (%s) → %d paradas\n",
				r.routeID, r.trip.TripID, r.trip.TripDesc, len(details.Stops))
			detailCh <- detailResult{r.routeID, r.trip, details}
		}(ref)
	}
	wg.Wait()
	close(detailCh)

	seen := make(map[int64]struct{})
	var stops []api.Stop
	var routeStops []api.RouteStop
	var shapes []api.Shape

	for r := range detailCh {
		if r.details.Shape != "" {
			shapes = append(shapes, api.Shape{
				TripID:       fmt.Sprintf("%d", r.trip.TripID),
				ShapeEncoded: r.details.Shape,
			})
		}
		for pos, s := range r.details.Stops {
			if _, ok := seen[s.StopID]; !ok {
				seen[s.StopID] = struct{}{}
				stops = append(stops, api.Stop{
					StopID: s.StopID,
					Name:   s.Name,
					Lat:    s.Lat,
					Lng:    s.Lng,
				})
			}
			routeStops = append(routeStops, api.RouteStop{
				RouteID:     r.routeID,
				TripID:      fmt.Sprintf("%d", r.trip.TripID),
				StopID:      s.StopID,
				Position:    pos,
				IntSeconds:  s.Int,
				WaitSeconds: s.Wait,
			})
		}
	}

	if len(stops) == 0 {
		fmt.Println("stops: nenhuma parada coletada")
		return nil
	}

	// Monta targets com trip IDs atuais para o VehicleWorker
	var targets []api.VehicleAPIRequest
	for _, r := range routes {
		targets = append(targets, api.VehicleAPIRequest{
			RouteID: r.RouteID,
			TripID:  r.TripID,
		})
	}

	save := func(path, label string, err error) {
		if err != nil {
			fmt.Printf("stops: erro ao salvar %s: %v\n", path, err)
		} else {
			fmt.Printf("stops: %s → %s\n", label, path)
		}
	}

	save("data/stops.parquet", fmt.Sprintf("%d paradas únicas", len(stops)),
		parquet.WriteFile("data/stops.parquet", stops))
	save("data/route_stops.parquet", fmt.Sprintf("%d registros", len(routeStops)),
		parquet.WriteFile("data/route_stops.parquet", routeStops))
	save("data/routes.parquet", fmt.Sprintf("%d rotas", len(routes)),
		parquet.WriteFile("data/routes.parquet", routes))
	save("data/schedules.parquet", fmt.Sprintf("%d horários programados", len(schedules)),
		parquet.WriteFile("data/schedules.parquet", schedules))
	save("data/shapes.parquet", fmt.Sprintf("%d shapes", len(shapes)),
		parquet.WriteFile("data/shapes.parquet", shapes))

	return targets
}
