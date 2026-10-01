package main

import (
	"bus-api/internal/api"
	"bus-api/internal/worker"
	"time"
)

func main() {
	targets := []api.VehicleAPIRequest{
		// Linha 1
		{RouteID: "942455", TripID: "8290932"},
		{RouteID: "942455", TripID: "8290933"},
	
		// Linha 4
		{RouteID: "942445", TripID: "8290845"},
	
		// Linha 6
		{RouteID: "942430", TripID: "8290735"},
	
		// Linha 8
		{RouteID: "942428", TripID: "8290713"},
		{RouteID: "942428", TripID: "8290711"},
	
		// Linha 13
		{RouteID: "942431", TripID: "8290740"},
		{RouteID: "942431", TripID: "8290745"},
	
		// Linha 18
		{RouteID: "942434", TripID: "8290774"},
		{RouteID: "942434", TripID: "8290773"},
	
		// Linha 20
		{RouteID: "942450", TripID: "8290898"},
		{RouteID: "942450", TripID: "8290897"},
	
		// Linha 27
		{RouteID: "942454", TripID: "8290922"},
		{RouteID: "942454", TripID: "8290928"},
	}

	ticker := time.NewTicker(time.Second * 30)
	w := worker.NewVehicleWorker(targets)

	for range ticker.C {
		w.Run()
	}
}