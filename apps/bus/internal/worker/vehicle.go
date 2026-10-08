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

func fetchVehicle(req api.VehicleAPIRequest, client *http.Client) ([]api.VehicleAPIResponse, error) {
	url := fmt.Sprintf(
		"https://mobilibus.com/api/vehicles?origin=web&trip_id=%s&route_id=%s",
		req.TripID,
		req.RouteID,
	)

	resp, err := client.Get(url)
	if err != nil {
		return nil, err
	}

	defer resp.Body.Close()

	var data []api.VehicleAPIResponse
	if err := json.NewDecoder(resp.Body).Decode(&data); err != nil {
		return nil, err
	}

	fmt.Printf("vehicle: trip %s route %s → %d veículos\n", req.TripID, req.RouteID, len(data))

	return data, nil
}

type VehicleWorker struct {
	targets []api.VehicleAPIRequest
	client  *http.Client
}

func NewVehicleWorker(targets []api.VehicleAPIRequest) *VehicleWorker {
	return &VehicleWorker{
		targets: targets,
		client:  &http.Client{Timeout: 10 * time.Second},
	}
}

func (w *VehicleWorker) Run() {
	var wg sync.WaitGroup
	ch := make(chan []api.VehicleAPIResponse, len(w.targets))

	for _, p := range w.targets {
		wg.Add(1)

		go func(param api.VehicleAPIRequest) {
			defer wg.Done()
			dados, err := fetchVehicle(param, w.client)
			if err == nil {
				for i := range dados {
					dados[i].TripID = param.TripID
					dados[i].RouteID = param.RouteID
				}
				ch <- dados
			}
		}(p)
	}

	wg.Wait()
	close(ch)

	var dataset []api.VehicleAPIResponse
	for batch := range ch {
		dataset = append(dataset, batch...)
	}

	if len(dataset) > 0 {
		filename := fmt.Sprintf("data/%s.parquet", time.Now().Format("20060102_150405"))
		_ = parquet.WriteFile(filename, dataset)
	}
}
