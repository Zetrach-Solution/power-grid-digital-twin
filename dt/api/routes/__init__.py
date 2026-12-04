"""The API's routes, one module per feature. Each module's `add_routes(router, store)` adds its routes to the `APIRouter` it is given; the catalogue and
the exports also take the application's one `DatasetFiles` (dt/api/dataset_export.py), which both of them read.

`create_app` (dt/api/app.py) passes the application's own router, `app.router`, to each feature in one fixed order, and that order is the order
Starlette tries the routes in: a greedy `{key:path}` route added too early would take another route's requests. A feature whose routes are not next
to each other in that order has one function per run of routes (frames, headroom). tests/unit/test_api_route_snapshot.py holds the order and the
OpenAPI document.

Why not `app.include_router`: the FastAPI in the lock keeps an included router as one wrapper entry in `app.routes` rather than copying its routes
there, and `check_routes`, the byte routes and the immutable routes of `finish_app` read `app.routes`. Adding the routes to `app.router` builds
the same route objects `@app.get` built.

Every handler declares `response_model=None` because it is annotated `-> Any` (the modules are type checked strictly): FastAPI would otherwise
take the annotation as the response model. None is what the unannotated handlers had.

The functions of dt/api/app.py are called through that module (`api.series_left_out`, ...), as the routes did when they lived there, so a
test that replaces one replaces it for every route.
"""
