.PHONY: up down test sim logs

up:
	docker compose up -d --build

down:
	docker compose down

sim:
	docker compose --profile simulation up -d --build

logs:
	docker compose logs -f --tail=100 backend

test:
	cd backend && python -m pytest -q
	cd ai-service && python -m pytest -q
