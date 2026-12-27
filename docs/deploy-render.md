# The hosted demo on Render's free plan

One free web service runs the pages, API, worker and Postgres in one container. [render.yaml](../render.yaml) describes it.

**This is for a throwaway demo and is not a production setup.** The database lives inside the container, its crash safety is switched off for speed, and all its data is lost at every restart. That is fine here, because the demo resets at every start anyway. A real installation needs a separate Postgres, as in `docker-compose.yml`, and backups, which this project does not set up.

Render's documentation was read on 27 December 2026.

## Limits to know first

| Limit | What it means here |
|---|---|
| The service sleeps after 15 minutes without traffic | The next visitor waits. Render says about one minute, and shows its own loading page first |
| [0.1 CPU](https://render.com/docs/compute-plans) and 512 MB | Memory is enough, the CPU is slow. See the test below |
| 750 free hours a month per workspace | Enough for one service that never sleeps, not for two |
| [5 GB of outbound traffic](https://render.com/docs/outbound-bandwidth) and [500 build minutes](https://render.com/docs/build-pipeline) a month | Without a payment method Render suspends services or stops builds. **With one, it bills you** |
| Render may restart a free service at any time | The demo starts again from clean data |

## Deploy it yourself

1. Sign up at [render.com](https://render.com) and stay on the free Hobby workspace. To be sure that it costs nothing, do not add a payment method.
2. In the dashboard choose **New > Blueprint**.
3. Connect GitHub. Give Render access to **only** the `orderrelay` repository. It can stay private.
4. Select the repository and the branch `main`. Check that there is one web service, that it says **Free**, and that no database is listed. Then confirm. This is the step that deploys.
5. Wait until the service is live, then open its `onrender.com` address and run the demo once.

No password or setting has to be typed anywhere. Postgres accepts connections only from inside its own container.

**Later versions:** pushing code does not deploy. Open the service and choose **Manual Deploy**. Changing `render.yaml` can still trigger a deploy.

There is nothing to renew. The earlier plan used Render's free Postgres, which expires after 30 days.

## How the container starts

1. Postgres, whose database was created and filled while the image was built
2. Migrations
3. Sample data, back to the start
4. API
5. Worker

A worker that dies is started again. If Postgres dies, `/healthz` answers 503 and Render restarts the container.

## What was tested

The linux/amd64 image, which is Render's processor type, ran on an Apple M4 laptop with 512 MB, no swap and 0.1 CPU. The laptop has an ARM processor, so the image ran **under emulation**. That makes it slower and changes its memory use, so the numbers on Render will differ.

| | Measured on 27 December 2026 |
|---|---|
| Peak memory after the full demo on desktop and phone, the shared-demo checks and 5 dry runs | 265 MiB of 512 MiB |
| Memory during 4 rounds of a reset and 8 dry runs each | level at 198 to 199 MiB |
| Peak memory after seven messages of 15 KB with 104 lines each | 247 MiB, no out-of-memory kill |
| From container start to healthy | 82 s for a new container, 58 s after a restart |
| Dry run on 1,000 past replies | 0.7 to 1.7 s in five runs |
| Worker killed with `kill -9` | started again; the next message was decided after 46 s |
| Postgres killed with `kill -9` | `/healthz` answers 503 in about 1 s; after a restart by hand the demo was healthy with clean data |
| Worker and its restart loop both killed | `/healthz` answers 503 |

Not tested: Render itself, including whether it restarts the container after a failed health check as its documentation says.

```bash
docker build --platform linux/amd64 -t orderrelay-hosted .
docker run -d --name hosted --platform linux/amd64 --memory 512m --memory-swap 512m --cpus 0.1 -p 127.0.0.1:3002:10000 orderrelay-hosted
docker exec hosted cat /sys/fs/cgroup/memory.peak
```
