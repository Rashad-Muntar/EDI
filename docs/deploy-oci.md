# Oracle Cloud ARM deployment

Use an Always Free eligible `VM.Standard.A1.Flex` instance in your tenancy's
home region. Check your available A1 and block volume quotas before provisioning.
Oracle can reclaim idle Always Free instances, so restart policies help with host
reboots but do not guarantee continuous availability. Keep backups of PostgreSQL
and original files outside the VM. [Oracle Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)

## Run the existing stack

Install Docker Engine and Docker Compose 2.24.4 or newer on the VM. Copy
`.env.example` to `.env` for a new installation and restrict the file to your
deployment account. Keep the connection URLs pointed at the Compose services
`postgres`, `valkey`, and `ollama`. Set matching strong PostgreSQL credentials
and percent-encode reserved characters in database URLs. Set `APP_ENV=production`,
a strong `JWT_SECRET_KEY`, `COOKIE_SECURE=true`, and the deployed frontend origin
in `CORS_ORIGINS` and `INVITATION_FRONTEND_URL`. Supply SMTP settings if invitations
should send email. Add `GEMINI_API_KEY` if the synthetic playground should use Gemini.

```bash
sudo systemctl enable --now docker
docker compose -f docker-compose.yml -f docker-compose.oci.yml --profile llm config --quiet
docker compose -f docker-compose.yml -f docker-compose.oci.yml --profile llm run --rm --build api alembic upgrade head
docker compose -f docker-compose.yml -f docker-compose.oci.yml --profile llm up -d --build
docker compose -f docker-compose.yml -f docker-compose.oci.yml --profile llm exec ollama ollama pull llama3.2:3b
curl --fail http://127.0.0.1:8000/api/v1/health/ready
```

On a fresh database, provision the Platform Super Admin using `python -m app.cli
seed-super-admin` inside the API container before admitting users. The deployment
overlay sets restarts and limits host port exposure. It uses the base stack's
images, commands, profiles, and named volumes. Use the same Compose project name
and directory for upgrades so the existing volumes are reused.

## Publish the HTTPS API

Point the API hostname to the VPS and install Caddy as a host service. Allow
TCP 80 and 443 in the Oracle and host firewalls. Restrict SSH to authorized
source addresses. The API listens on IPv4 loopback on the host. PostgreSQL,
Valkey, and Ollama are available to the stack over the Compose network.

Use this Caddyfile with your API hostname. [Caddy Automatic HTTPS](https://caddyserver.com/docs/automatic-https)

```caddy
api.example.com {
    handle /api/v1/* {
        reverse_proxy 127.0.0.1:8000
    }
    handle {
        respond 404
    }
}
```

Enable Caddy on boot and confirm `https://api.example.com/api/v1/health/ready`
returns success from outside the VM. For a frontend on a different site, point
its same-origin `/api/v1/:path*` rewrite at
`https://api.example.com/api/v1/:path*` and leave `VITE_API_BASE_URL` unset so the
existing refresh cookie works. For HTTPS subdomains of the same site, the frontend
can use `VITE_API_BASE_URL=https://api.example.com/api/v1`. [Vercel rewrites](https://vercel.com/docs/routing/rewrites)
