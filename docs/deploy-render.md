# The hosted demo on Render's free plan

One free web service runs the pages, API and worker in one container. One free Postgres holds the made-up data. [render.yaml](../render.yaml) describes both. Render's documentation was read on 27 December 2026.

## Limits to know first

| Limit | What it means here |
|---|---|
| [Free Postgres expires after 30 days](https://render.com/docs/free) and is deleted 14 days later | **The demo stops every 30 days** until the database is created again (below) |
| One free Postgres per workspace | It cannot sit next to another free database |
| The service sleeps after 15 minutes without traffic | The next visitor waits. Render says about one minute, and shows its own loading page first |
| [0.1 CPU](https://render.com/docs/compute-plans) and 512 MB | Memory is plenty, the CPU is slow. See the test below |
| 750 free hours a month per workspace | Enough for one service that never sleeps, not for two |
| [5 GB of outbound traffic](https://render.com/docs/outbound-bandwidth) and [500 build minutes](https://render.com/docs/build-pipeline) a month | Without a payment method Render suspends services or stops builds. **With one, it bills you** |
| Render may restart a free service at any time | The demo starts again from clean data |

## Deploy it yourself

1. Sign up at [render.com](https://render.com) and stay on the free Hobby workspace. To be sure that it costs nothing, do not add a payment method.
2. In the dashboard choose **New > Blueprint**.
3. Connect GitHub. Give Render access to **only** the `orderrelay` repository. It can stay private.
4. Select the repository and the branch `main`. Check that both resources say **Free**, then confirm. This is the step that deploys.
5. Wait until the service is live, then open its `onrender.com` address and run the demo once.

No password has to be typed anywhere: Render gives the database address to the service by itself.

**Later versions:** pushing code does not deploy. Open the service and choose **Manual Deploy**. Changing `render.yaml` can still trigger a deploy.

**Every 30 days:** delete the database `orderrelay-demo-db`, sync the Blueprint again so that it creates a new one, then deploy the service. Nothing of value is lost, because the demo resets anyway.

## What was tested

The same image ran on an Apple M4 laptop with Render's limits: 512 MB without swap and 0.1 CPU, and Postgres 17 with 256 MB and 0.1 CPU. The numbers on Render will differ, because its processors are different.

| | Measured on 27 December 2026 |
|---|---|
| Peak memory after three browser runs (desktop, phone, two visitors) | 102 MiB of 512 MiB |
| Peak memory after seven messages of 15 KB with 104 lines each | 107 MiB, no out-of-memory kill |
| From container start to healthy | 32.0 s, 14 s and 7.9 s in three starts |
| Worker killed with `kill -9` | started again; the next message was decided within 8 s |
| Worker and its restart loop both killed | `/healthz` answers 503, so Render restarts the container |
| Container restarted | back to the sample order, nothing else left |

The kill and restart checks and the first two starts ran on builds that differed from the final one only in the message size limit (64 KB, now 16 KB). An image for Render's processor type (linux/amd64) was built, but not run.

```bash
docker build -t orderrelay-hosted .
docker network create hosted
docker run -d --name hosted-db --network hosted --memory 256m --cpus 0.1 -e POSTGRES_USER=u -e POSTGRES_PASSWORD=local-only -e POSTGRES_DB=orderrelay_demo postgres:17-alpine
docker run -d --name hosted-web --network hosted --memory 512m --memory-swap 512m --cpus 0.1 -p 127.0.0.1:3002:10000 -e DATABASE_URL=postgresql://u:local-only@hosted-db/orderrelay_demo -e DEMO_MODE=true -e LLM_PROVIDER=recorded orderrelay-hosted
docker exec hosted-web cat /sys/fs/cgroup/memory.peak
```
