package main

import (
	"codelab/backend/internal/handlers"
	"codelab/backend/internal/middlewares"
	"codelab/backend/internal/usecases/neighborhood"
	"codelab/backend/internal/usecases/user"
	"codelab/backend/internal/usecases/weather"
	"codelab/backend/pkg/config"
	"codelab/backend/pkg/database"
	"codelab/backend/pkg/migrations"
	"codelab/backend/pkg/server"
	"codelab/backend/pkg/token"
	"context"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"
)

/*
Função principal.

Inicializa manualmente as dependências da aplicação:
configuração, banco de dados, migrações, casos de uso,
handlers e servidor HTTP.
*/

// @title Weather API
// @version 1.0
// @description Weather API docs
// @host localhost:8080
// @securityDefinitions.apikey BearerAuth
// @in header
// @name Authorization
// @description Coloque o token JWT no formato: Bearer {token}

func main() {
	// Criar configuração
	conf, err := config.NewConfig()
	if err != nil {
		panic("Falha na config")
	}

	// Conectar DB
	db, err := database.NewDatabaseConnection(conf)
	if err != nil {
		panic("Falha no banco de dados")
	}

	// Migrar
	if err := migrations.ApplyMigrations(db); err != nil {
		panic("Falha na migração")
	}

	// Criar serviço de tokens
	tokenDoer := token.NewJWTDoer(conf)

	// Criar casos de uso: usuário
	createUserUseCase := user.NewCreateUserUseCase(db)
	loginUserUseCase := user.NewLoginUserUseCase(db, tokenDoer)

	// Criar casos de uso: bairro
	createNeighborhoodUseCase := neighborhood.NewCreateNeighborhoodUseCase(db)
	updateNeighborhoodUseCase := neighborhood.NewUpdateNeighborhoodUseCase(db)
	deleteNeighborhoodUseCase := neighborhood.NewDeleteNeighborhoodUseCase(db)
	findActiveUseCase := neighborhood.NewFindActiveNeighborhoodsUseCase(db)
	findAllUseCase := neighborhood.NewFindAllNeighborhoodsUseCase(db)
	findByIdUseCase := neighborhood.NewFindNeighborhoodByIdUseCase(db)
	findWeatherUseCase := neighborhood.NewFindNeighborhoodWeatherUseCase(db)

	// Criar serviço de coleta de dados
	collectWeatherUseCase := weather.NewCollectWeatherDataUseCase(db, conf)
	collectScheduler := weather.NewWeatherScheduler(collectWeatherUseCase)

	stopChan := weather.InitWeatherScheduler(collectScheduler)
	defer close(stopChan)

	// Criar rotas
	router := server.NewRouter()

	// Middleware de auth
	auth := middlewares.NewAuthMiddleware(tokenDoer)

	// Conectar rotas bairro
	neighborhoodHandler := handlers.NewNeighborhoodHandler(
		createNeighborhoodUseCase,
		updateNeighborhoodUseCase,
		deleteNeighborhoodUseCase,
		findByIdUseCase,
		findAllUseCase,
		findActiveUseCase,
		findWeatherUseCase,
	)
	neighborhoodHandler.Register(router, auth)

	// Conectar rotas usuário
	userHandler := handlers.NewUserHandler(
		createUserUseCase,
		loginUserUseCase,
	)
	userHandler.Register(router, auth)
	swaggerHandler := handlers.NewSwaggerHandler()
	swaggerHandler.Register(router)
	// Rodar
	srv := server.NewServer(router)

	ln, err := net.Listen("tcp", srv.Addr)
	if err != nil {
		panic(err)
	}

	// Graceful shutdown
	go func() {
		log.Println("Server started on", srv.Addr)
		if err := srv.Serve(ln); err != nil && err != http.ErrServerClosed {
			log.Fatal("Server error:", err)
		}
	}()

	quit := make(chan os.Signal, 1)
	signal.Notify(quit, syscall.SIGINT, syscall.SIGTERM)
	<-quit

	log.Println("Shutting down server...")
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()

	if err := srv.Shutdown(ctx); err != nil {
		log.Fatal("Server forced to shutdown:", err)
	}

	log.Println("Server exited")
}
