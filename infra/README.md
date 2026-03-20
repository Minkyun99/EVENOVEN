# Infra

Current deployment files:

- `.gitlab-ci.yml`
- `infra/deploy.sh`
- `infra/systemd/backend.service`
- `infra/systemd/frontend.service`
- `infra/nginx/b209-app.conf`

Current deployment assumptions:

- Backend runs with `backend/.env` and `SPRING_PROFILES_ACTIVE` from the env file
- If `REDIS_HOST` is `localhost` or `127.0.0.1`, `redis-server` must be installed on the server and will be started during deploy
- Frontend runs with `frontend/bakery-detail-web/.env.production.local`
- Frontend deployment must pass Linux `npm run build` on Node 20 before server deploy
- Runtime process management uses `systemd`, not `nohup`
