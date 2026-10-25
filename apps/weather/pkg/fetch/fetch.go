package fetch

import (
	"codelab/backend/internal/domain"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"time"
)

var client = &http.Client{Timeout: 30 * time.Second}

func Fetch(url string) (*domain.ApiResp, error) {
	response, err := client.Get(url)
	if err != nil {
		return nil, err
	}
	defer response.Body.Close()

	if response.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("weather API HTTP %d", response.StatusCode)
	}
	var data domain.ApiResp
	if err := json.NewDecoder(io.LimitReader(response.Body, 2<<20)).Decode(&data); err != nil {
		return nil, err
	}
	if data.Error {
		return nil, fmt.Errorf("weather API: %s", data.Reason)
	}
	if data.Current == nil || data.Current.Time <= 0 || data.Current.Interval <= 0 {
		return nil, fmt.Errorf("weather API returned no valid current data")
	}
	return &data, nil
}
