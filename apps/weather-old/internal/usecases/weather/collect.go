package weather

import (
	"codelab/backend/internal/domain"
	"codelab/backend/pkg/config"
	"codelab/backend/pkg/fetch"
	"context"
	"errors"
	"fmt"
	"net/url"
	"strconv"
	"sync"
	"time"

	"gorm.io/gorm"
)

const currentVariables = "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,precipitation,rain,showers,snowfall,weather_code,cloud_cover,pressure_msl,surface_pressure,wind_speed_10m,wind_direction_10m,wind_gusts_10m"

type CollectWeatherDataUseCase struct {
	db      *gorm.DB
	workers int
	api     string
}

func NewCollectWeatherDataUseCase(db *gorm.DB, config *config.Config) *CollectWeatherDataUseCase {
	return &CollectWeatherDataUseCase{db, config.Workers, config.API}
}

func weatherURL(base string, latitude, longitude float32) (string, error) {
	if base == "" {
		base = "https://api.open-meteo.com/v1/forecast"
	}
	u, err := url.Parse(base)
	if err != nil {
		return "", err
	}
	if u.Host == "" || (u.Scheme != "http" && u.Scheme != "https") {
		return "", fmt.Errorf("invalid weather API URL")
	}
	q := u.Query()
	q.Set("latitude", strconv.FormatFloat(float64(latitude), 'f', -1, 32))
	q.Set("longitude", strconv.FormatFloat(float64(longitude), 'f', -1, 32))
	q.Set("current", currentVariables)
	q.Set("timeformat", "unixtime")
	q.Set("timezone", "America/Sao_Paulo")
	q.Set("temperature_unit", "celsius")
	q.Set("wind_speed_unit", "kmh")
	q.Set("precipitation_unit", "mm")
	u.RawQuery = q.Encode()
	return u.String(), nil
}

func (usecase *CollectWeatherDataUseCase) Execute() error {
	if usecase.workers < 1 {
		return fmt.Errorf("workers must be positive")
	}
	ctx := context.Background()
	neighborhoods, err := gorm.G[domain.Neighborhood](usecase.db).
		Where("active = ? AND deleted_at IS NULL", true).Find(ctx)
	if err != nil {
		return err
	}
	if len(neighborhoods) == 0 {
		return fmt.Errorf("no neighborhoods to fetch")
	}
	targets := make(chan domain.NeighborhoodInfoDTO, len(neighborhoods))
	failures := make(chan error, len(neighborhoods))
	data := make(chan domain.WeatherData, len(neighborhoods))
	for _, neighborhood := range neighborhoods {
		endpoint, err := weatherURL(usecase.api, neighborhood.Latitude, neighborhood.Longitude)
		if err != nil {
			return err
		}
		targets <- domain.NeighborhoodInfoDTO{ID: neighborhood.ID, URL: endpoint}
	}
	close(targets)
	var wg sync.WaitGroup
	for i := 0; i < usecase.workers; i++ {
		wg.Add(1)
		go worker(targets, failures, data, &wg)
	}
	wg.Wait()
	close(data)
	close(failures)
	var errs []error
	for err := range failures {
		errs = append(errs, err)
	}
	for weather := range data {
		if err := usecase.db.WithContext(ctx).Create(&weather).Error; err != nil {
			errs = append(errs, fmt.Errorf("save neighborhood %d: %w", weather.CollectedFrom, err))
		}
	}
	return errors.Join(errs...)
}

func worker(targets <-chan domain.NeighborhoodInfoDTO, failures chan<- error, data chan<- domain.WeatherData, wg *sync.WaitGroup) {
	defer wg.Done()
	for target := range targets {
		result, err := fetch.Fetch(target.URL)
		if err != nil {
			failures <- fmt.Errorf("fetch neighborhood %d: %w", target.ID, err)
			continue
		}
		weather, err := parse(result, target.ID)
		if err != nil {
			failures <- fmt.Errorf("parse neighborhood %d: %w", target.ID, err)
			continue
		}
		data <- weather
	}
}

func parse(data *domain.ApiResp, neighborhood uint) (domain.WeatherData, error) {
	if data == nil || data.Current == nil || data.Current.Time <= 0 || data.Current.Interval <= 0 {
		return domain.WeatherData{}, fmt.Errorf("missing weather observation time/interval")
	}
	c := data.Current
	var isDay *bool
	if c.IsDay != nil {
		if *c.IsDay != 0 && *c.IsDay != 1 {
			return domain.WeatherData{}, fmt.Errorf("invalid is_day")
		}
		value := *c.IsDay == 1
		isDay = &value
	}
	now := time.Now().UTC()
	observed := time.Unix(c.Time, 0).UTC()
	return domain.WeatherData{
		Temperature: c.Temperature2m, Humidity: c.RelativeHumidity2m,
		RainVolume: c.Rain, Code: c.Code, ObservedAt: &observed,
		IntervalSeconds: c.Interval, ApparentTemperature: c.ApparentTemperature,
		Precipitation: c.Precipitation, Showers: c.Showers, Snowfall: c.Snowfall,
		CloudCover: c.CloudCover, PressureMSL: c.PressureMSL, SurfacePressure: c.SurfacePressure,
		WindSpeed10m: c.WindSpeed10m, WindDirection10m: c.WindDirection10m,
		WindGusts10m: c.WindGusts10m, IsDay: isDay,
		GridLatitude: data.Latitude, GridLongitude: data.Longitude, Elevation: data.Elevation,
		CollectedFrom: neighborhood, CollectedAt: now, CreatedAt: now, UpdatedAt: now,
	}, nil
}
