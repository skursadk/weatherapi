# Prompts

## Prompt1

I want you to build an application as its described in @README.md  file. First read the requirements and ask for any missing info. Before starting to build the application let me know the decisions you made and  get approval.  Make sure the code is not exaggerated

## Prompt 2

1. Python is better
2. Default weather should be Celcius and no need to make it adjustable
3. Its ok to add the whole response_body as JSONB as that might be needed in debugging
4. You can find the OPEN_WEATHER_API_KEY at .env file

For the location, do expect city names, you can use URL-encoded as you said
And please keep that in your mind that responsiveness is more important than audit. If writing responses to db fails, it should not fail the response in anyway.
No need for ratelimiting. Obviously we will use cache but other than that the main rate limit is not this backend service's concern
For the graceful shutdown make sure that you drain the in flight requests

## Prompt 3

1) Build REDIS URL and Database URL inside the app and expect DB USERNAME, PASSWORD, HOSTS etc. 
2) Run it in docker-compose and conduct real tests

## Prompt 4

Why did you calculate request duration and counts manually? Can you use prometheus libraries doing the same things automatically? 

## Prompt 5

Ok now. I want you to add prometheus and grafana to the docker-compose where prometheus scrapes the metrics endpoint.
and I want you to build a dashboard about those metrics via json or something. 
and Run aggressive real tests including 
- differen cities, 
- wrong cities, 
- same cities multiple time,
- shutdown postgress and run tests
- shutdown redis and run tests
- check health and readiness probe when redis or postgres are not reachable

## Prompt 6

I think we should update the readiness point. It was my bad that I told you to mark it non ready if redis or postgres is not reachable. But I think it makes more sense to keep it as ready even they are down because they can serve the traffic. Its infra monitoring responsibility to check the availability of the redis and postgress. But make sure you produce logs in ERROR format if any of them is unreachable. 
And what about log leveling, do you have default log levelling enabled? Log level should also be got from env variable like INFO, DEBUG, ERROR
