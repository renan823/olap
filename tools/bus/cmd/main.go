package main

import (
	"bus-api/internal/api"
	"bus-api/internal/worker"
	"time"
)

func main() {
	// Apenas os route_ids que queremos monitorar.
	// Os trip_ids atuais são descobertos automaticamente via timetable API pelo StopsWorker.
	routes := []api.VehicleAPIRequest{
		{RouteID: "942455"}, // Linha 01  — Pacaembu x UFSCar Norte
		{RouteID: "942465"}, // Linha 02  — Arco-íris / Mãe Preta
		{RouteID: "942446"}, // Linha 03  — Azulville x Estação Norte
		{RouteID: "942445"}, // Linha 04  — Vila São José x Redenção
		{RouteID: "942430"}, // Linha 06  — Cardinalli x Vila São José
		{RouteID: "942428"}, // Linha 08  — Maria Stella Fagá x Distrito Industrial
		{RouteID: "942469"}, // Linha 08  — Circular 2
		{RouteID: "942461"}, // Linha 09  — Paineiras
		{RouteID: "942431"}, // Linha 13  — Romeu Tortorelli x Astolpho L. Prado
		{RouteID: "942460"}, // Linha 14  — Bom Sucesso
		{RouteID: "942458"}, // Linha 15  — Assistência
		{RouteID: "942434"}, // Linha 18  — Planalto Verde x Vila Nery
		{RouteID: "942450"}, // Linha 20  — Maria Stella Fagá x Shopping
		{RouteID: "942459"}, // Linha 21  — Jd Novo Kenedy
		{RouteID: "942467"}, // Linha 23  — Jd Novo/Rodoviária
		{RouteID: "942468"}, // Linha 24  — Jd Novo/Inocoop
		{RouteID: "942457"}, // Linha 25  — Cedrinho x São Carlos 8
		{RouteID: "942454"}, // Linha 27  — Santa Felícia x Antenor Garcia
		{RouteID: "942423"}, // Linha 30  — Medeiros x Jockey Club
		{RouteID: "942420"}, // Linha 31  — Itamaraty x Belvedere
		{RouteID: "942429"}, // Linha 34  — Douradinho x Novo Mundo
		{RouteID: "942427"}, // Linha 36  — Novo Horizonte x Paulistano
		{RouteID: "942432"}, // Linha 38  — Pq. Fehr x Gonzaga
		{RouteID: "942439"}, // Linha 40  — Antenor Garcia x Santa Felícia
		{RouteID: "942438"}, // Linha 41  — Arnon de Melo x Cidade Aracy I
		{RouteID: "942421"}, // Linha 42  — Azulville x Shopping
		{RouteID: "942436"}, // Linha 43  — Jockey Club x Shopping
		{RouteID: "942451"}, // Linha 44  — Água Vermelha x Estação
		{RouteID: "942442"}, // Linha 50  — Antenor Garcia x Estação Norte
		{RouteID: "942440"}, // Linha 52  — Estação Fepasa x Santa Eudóxia
		{RouteID: "942437"}, // Linha 53  — Jockey Club x UFSCar USE
		{RouteID: "942435"}, // Linha 54  — Jd. Embaré x Estação Fepasa
		{RouteID: "942452"}, // Linha 55  — Zavaglia x Arnon de Mello
		{RouteID: "942448"}, // Linha 57  — Douradinho x Estação Fepasa
		{RouteID: "942447"}, // Linha 58  — Estação x Samambaia
		{RouteID: "942426"}, // Linha 60  — Zavaglia x Centro
		{RouteID: "942422"}, // Linha 63  — Estação Norte x Novo Horizonte
		{RouteID: "942449"}, // Linha 64  — Estação Norte x UFSCar USE
		{RouteID: "942443"}, // Linha 69  — Estação x Balneário 29
		{RouteID: "942433"}, // Linha 70  — Circular UFSCar
		{RouteID: "942444"}, // Linha 71  — Medeiros x Villeneuve
		{RouteID: "942456"}, // Linha 72  — Arcoville x Centro
		{RouteID: "942453"}, // Linha 73  — CEME x Centro
		{RouteID: "942424"}, // Linha ESP109 — Antenor Garcia x SESI
		{RouteID: "942425"}, // Linha ESP110 — Araucária x Estação Fepasa
		{RouteID: "942462"}, // Linha 22.6 — Brascabos - Paineiras/Boa Vista
		{RouteID: "942466"}, // Linha 22.2 — Brascabos - Boa Vista
		{RouteID: "942463"}, // Linha 22.9 — Brascabos - Extra A
		{RouteID: "942464"}, // Linha 27.1 — Whirlpool - Bom Sucesso
	}

	// StopsWorker busca os trip_ids atuais via timetable API e salva os parquets de referência.
	targets := worker.NewStopsWorker(routes).Run()

	ticker := time.NewTicker(time.Second * 30)
	w := worker.NewVehicleWorker(targets)

	for range ticker.C {
		w.Run()
	}
}
