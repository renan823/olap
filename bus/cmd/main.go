package main

import (
	"bus-api/internal/api"
	"bus-api/internal/worker"
	"time"
)

func main() {
	targets := []api.VehicleAPIRequest{
		api.VehicleAPIRequest{RouteID: "942431", TripID: "8054381"},
	}

	ticker := time.NewTicker(time.Minute)
	w := worker.NewVehicleWorker(targets)

	for range ticker.C {
		w.Run()
	}
}