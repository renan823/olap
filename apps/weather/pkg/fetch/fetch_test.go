package fetch

import (
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestFetchRejectsErrorsAndMissingData(t *testing.T) {
	for _, tc := range []struct {
		status int
		body   string
	}{
		{429, `{"error":true}`}, {200, `{"error":true,"reason":"bad query"}`},
		{200, `{}`}, {200, `not json`},
	} {
		server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			w.WriteHeader(tc.status)
			_, _ = w.Write([]byte(tc.body))
		}))
		_, err := Fetch(server.URL)
		server.Close()
		if err == nil {
			t.Fatalf("accepted %s", tc.body)
		}
	}
}
