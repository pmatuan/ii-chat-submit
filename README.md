# II-Chat

## 1. Run instructions
- Copy `app/be/.env.example` to `app/be/.env` and adjust secrets for the backend services.
- Copy `app/infra/.env.example` to `app/infra/.env` and set credentials for MinIO and MongoDB.
- After both environment files are configured, run `docker compose build` followed by `docker compose up -d` from `app/infra`.
- Verify the services are healthy via the container logs before accessing the application endpoints.

## 2. Demo video

- Refer to `demo.mp4` in the project root for a walkthrough of the platform capabilities.
