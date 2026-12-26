"""Corrections to the generic architecture scan. build_html.py runs this on every --init / --sync.

The scanner assumes a database, JWT login, migrations and a health endpoint. This app has none of them.
Routes still come from the scan; only their descriptions are set here, matched by handler name.
"""

AGGREGATOR = "src/main/java/com/example/scattergather/aggregator/"
PROVIDERS = "src/main/java/com/example/scattergather/providers/"

def _param(name, example, description, where="query", required=True, **schema):
    return {"name": name, "in": where, "required": required, "description": description, "example": example,
            "schema": {"type": "string", **schema}}


def _json(description, schema):
    return {"description": description, "content": {"application/json": {"schema": schema}}}


def _ref(name):
    return {"$ref": "#/components/schemas/" + name}


ROUTE = [_param("origin", "CAI", "Origin airport, 3 letters", pattern="^[A-Za-z]{3}$"),
         _param("destination", "DXB", "Destination airport, 3 letters", pattern="^[A-Za-z]{3}$")]
TIMEOUT = _param("timeoutMs", 1200, "Longest wait in ms. Try 700 to lose one provider, 50 to lose all three.",
                 required=False, type="integer", minimum=1, maximum=10000, default=1200)
BAD_INPUT = {"description": "Invalid or missing parameter"}

# Matched by handler name. parameters and responses are OpenAPI objects; build_html.py copies them into the spec.
ENDPOINTS = {
    "QuoteController.quotes": {
        "description": "Ask all providers in parallel and return whatever arrived before the deadline, sorted by "
                       "price. Still 200 with empty quotes when every provider fails.",
        "parameters": ROUTE + [TIMEOUT],
        "responses": {"200": _json("Quotes that arrived in time", _ref("AggregatedQuotes")), "400": BAD_INPUT}},
    "QuoteController.compare": {
        "description": "Run the same calls sequentially, then in parallel, and report both results and the speedup. "
                       "In the sequential run timeoutMs applies to each call.",
        "parameters": ROUTE + [TIMEOUT],
        "responses": {"200": _json("Both results", _ref("ComparisonResult")), "400": BAD_INPUT}},
    "ProviderController.quotes": {
        "description": "Simulated airline with configurable latency, failures, empty and partial replies.",
        "parameters": [_param("id", "airline-a", "Which airline", where="path",
                              enum=["airline-a", "airline-b", "airline-c"])]
                      + [_param("origin", "CAI", "Origin airport"), _param("destination", "DXB", "Destination airport")],
        "responses": {"200": _json("Quotes from this airline", {"type": "array", "items": _ref("FlightQuote")}),
                      "400": BAD_INPUT, "404": {"description": "Unknown airline"},
                      "500": {"description": "Simulated failure"}}},
}

MODULES = {
    "quote": ("Aggregator", "Scatter-Gather core: fans out to the providers, bounds the wait, merges the replies.",
              ["QuoteController", "ScatterGatherService", "QuoteProvider", "HttpQuoteProvider", "AggregatorConfig",
               "AggregatorProperties", "Quote", "AggregatedQuotes", "ProviderFailure", "ComparisonResult"], AGGREGATOR),
    "provider": ("Simulated Providers", "Stands in for three airline systems. Shares no code with the aggregator.",
                 ["ProviderController", "ProviderProperties"], PROVIDERS),
}


STRING = {"type": "string"}


def _schema(name, description, **fields):
    return {"name": name, "description": description,
            "fields": [{"name": f, "type": schema.get("type", "object"), "schema": schema}
                       for f, schema in fields.items()]}


def apply(data, root):
    data["meta"].update(
        displayName="Scatter-Gather Quote Aggregator",
        description="Learning demo: ask three flight providers at once, wait up to a deadline, merge what arrived.",
        techStack={"language": "Java 21", "framework": data["meta"]["techStack"]["framework"],
                   "concurrency": "CompletableFuture + bounded thread pool", "build": "Maven wrapper"})

    data["prerequisites"]["setupSteps"] = [
        {"step": 1, "title": "Build and test", "command": "./mvnw clean verify",
         "description": "Compile and run all tests. On Windows use .\\mvnw.cmd."},
        {"step": 2, "title": "Start the app", "command": "./mvnw spring-boot:run",
         "description": "Starts the aggregator and the simulated providers together on port 8080."},
        {"step": 3, "title": "Request quotes",
         "command": 'curl "http://localhost:8080/api/quotes?origin=CAI&destination=DXB&timeoutMs=1200"',
         "description": "Use timeoutMs=700 to lose one provider and timeoutMs=50 to lose all three."},
        {"step": 4, "title": "Optional: unpredictable providers",
         "command": "./mvnw spring-boot:run -Dspring-boot.run.profiles=chaos",
         "description": "Random delays, failures, empty replies and quotes with no price."},
    ]
    data["workspaces"] = [{
        "id": "app", "name": "scatter-gather-demo", "type": "backend",
        "description": "Single Spring Boot app holding both the aggregator and the simulated providers",
        "port": 8080, "entrypoint": "src/main/java/com/example/scattergather/ScatterGatherApplication.java"}]

    for module in data["modules"]:
        name, description, classes, folder = MODULES[module["id"]]
        module.update(name=name, description=description, files=[folder + c + ".java" for c in classes])
        for endpoint in module["endpoints"]:
            endpoint.update(ENDPOINTS[endpoint["handler"]])  # KeyError = new endpoint: describe it above

    data["permissions"] = {"description": "The app has no authentication. Every endpoint is public.",
                           "catalog": [], "details": []}
    data["systemEndpoints"] = []
    data["swaggerSchemas"].update(
        securityScheme="none",
        servers=[{"url": "http://localhost:8080", "description": "Local"}],
        schemas=[
            _schema("AggregatedQuotes", "Response of GET /api/quotes",
                    quotes={"type": "array", "items": _ref("Quote")},
                    respondedProviders={"type": "array", "items": {"type": "string"}},
                    timedOutOrFailedProviders={"type": "array", "items": _ref("ProviderFailure")},
                    elapsedMs={"type": "integer"}),
            _schema("Quote", "One flight offer", provider=STRING, flightNumber=STRING, origin=STRING,
                    destination=STRING, price={"type": "number"}, currency=STRING),
            _schema("ProviderFailure", "Why a provider is missing", provider=STRING,
                    reason={"type": "string", "enum": ["TIMEOUT", "ERROR", "REJECTED"]}, message=STRING),
            _schema("ComparisonResult", "Response of GET /api/quotes/compare-sequential",
                    sequential=_ref("AggregatedQuotes"), scatterGather=_ref("AggregatedQuotes"),
                    speedup={"type": "number"}),
            _schema("FlightQuote", "What a simulated airline sends. price may be null.", flightNumber=STRING,
                    price={"type": "number", "nullable": True}, currency=STRING),
        ])

    def node(id_, label):
        return {"id": id_, "label": label, "type": "app"}

    def edge(from_, to, label):
        return {"from": from_, "to": to, "label": label}

    data["systemArchitectureDiagram"] = {
        "description": "One app, two packages. The aggregator reaches the simulated providers only over HTTP.",
        "subgraphs": [
            {"id": "client_layer", "label": "Client", "nodes": [node("client", "curl or browser")]},
            {"id": "aggregator_layer", "label": "aggregator package", "nodes": [
                node("controller", "QuoteController"), node("service", "ScatterGatherService"),
                node("pool", "scatterPool - 12 threads, queue 24"), node("http", "HttpQuoteProvider x3")]},
            {"id": "provider_layer", "label": "providers package - simulated", "nodes": [
                node("airline_a", "AirlineA 200 ms"), node("airline_b", "AirlineB 500 ms"),
                node("airline_c", "AirlineC 900 ms")]},
        ],
        "edges": [
            edge("client", "controller", "GET /api/quotes"), edge("controller", "service", "deadline"),
            edge("service", "pool", "scatter - supplyAsync"), edge("pool", "http", "remaining time"),
            edge("http", "airline_a", "HTTP"), edge("http", "airline_b", "HTTP"), edge("http", "airline_c", "HTTP"),
            edge("http", "service", "gather - reply or failure"),
        ]}

    data["coreLayer"] = {
        "security": [],
        "middleware": [],
        "services": [
            {"name": "ScatterGatherService", "file": AGGREGATOR + "ScatterGatherService.java",
             "description": "Scatter, bound the wait, gather. Also runs the sequential version for comparison.",
             "exports": ["scatterGather", "sequential"]},
            {"name": "HttpQuoteProvider", "file": AGGREGATOR + "HttpQuoteProvider.java",
             "description": "Calls one provider over HTTP and gives up when the remaining time runs out.",
             "exports": ["name", "fetch"]},
            {"name": "AggregatorConfig", "file": AGGREGATOR + "AggregatorConfig.java",
             "description": "Creates the dedicated bounded thread pool and one HttpQuoteProvider per configured URL.",
             "exports": ["scatterPool", "quoteProviders"]},
        ]}

    steps = [
        ("QuoteController validates the parameters", "Bad airport codes or timeoutMs outside 1-10000 return 400."),
        ("SCATTER: one supplyAsync per provider on scatterPool",
         "All calls start before any is awaited. If the pool and its queue are full, that provider is REJECTED."),
        ("BOUND: orTimeout ends the waiting at the deadline",
         "It does not stop the worker thread, so the HTTP call also gets the remaining time as its own timeout."),
        ("handle() turns every outcome into a value",
         "Replies, timeouts and errors all become a ProviderResult, so one failure cannot sink the others."),
        ("GATHER: allOf(...).join(), then merge", "Quotes with no price are dropped; the rest are sorted by price."),
        ("JSON response with metadata", "quotes, respondedProviders, timedOutOrFailedProviders, elapsedMs."),
    ]
    data["dataFlow"] = {
        "requestPipeline": [{"step": s, "detail": d, "coreRef": "services"} for s, d in steps],
        "errorPipeline": [
            "Provider misses the deadline: listed as TIMEOUT, response is still 200",
            "Provider returns an HTTP error or is unreachable: listed as ERROR, response is still 200",
            "Thread pool and queue are full: listed as REJECTED, response is still 200",
            "Invalid request parameters: 400 from Spring validation, no provider is called",
        ],
        "tenantIsolation": "Not applicable: no users, no stored data. Requests share only the thread pool and HTTP client.",
    }
    return data
