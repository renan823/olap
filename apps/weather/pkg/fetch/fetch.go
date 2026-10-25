package fetch

import (
	"codelab/backend/internal/domain"
	"encoding/json"
	"io"
	"net/http"
)

/*
Função de fetch genérica.
Essa função só funciona utilizando GET.

Os dados são buscados na url e retornados
no formato de um map.
*/
func Fetch(url string) (*domain.ApiResp, error) {
	response, err := http.Get(url)
	if err != nil {
		return nil, err
	}
	defer response.Body.Close()

	bytes, err := io.ReadAll(response.Body)
	if err != nil {
		return nil, err
	}

	var data domain.ApiResp

	if err := json.Unmarshal(bytes, &data); err != nil {
		return nil, err
	}

	return &data, nil
}
